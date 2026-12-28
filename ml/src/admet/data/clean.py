"""Parse, sanitise, canonicalise, key, deduplicate, scaffold, tag.

Step order is load-bearing: canonicalisation happens before tokenisation, deduplication and
storage, always (04-DATA). Every removed molecule is written to the drop log with a reason --
the phase 1 gate requires the drop count per dataset to be explainable, which means "it dropped
41 rows" is not an acceptable answer on its own.

The order here extends 04-DATA section 6 with the three filters the clean config adds. Where they
slot in matters: salt-stripping runs BEFORE the element filter, because `allowed_elements` has no
sodium and filtering first would drop every sodium salt -- a large share of real drugs -- while
stripping first removes the counter-ion and passes the parent compound through.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from rdkit import Chem, RDLogger
from rdkit.Chem.Scaffolds import MurckoScaffold

from admet.tasks import is_classification

logger = logging.getLogger(__name__)

# RDKit writes parse failures to stderr by default. They are expected here -- an unparseable
# SMILES is a logged drop, not a crash -- so the native logger is silenced and the drop log
# becomes the single record of what was removed.
RDLogger.DisableLog("rdApp.*")

#: Charged atoms whose neutral form is unambiguous: a net charge with no adjacent counter-charge.
#: Zwitterions and quaternary nitrogens are deliberately excluded, because "neutralising" them
#: would invent a species that does not exist at physiological pH.
_NEUTRALISE_PATTERN = Chem.MolFromSmarts("[+1!h0!$([*]~[-1,-2,-3,-4]),-1!$([*]~[+1,+2,+3,+4])]")

#: The three columns every TDC ADMET dataset ships (04-DATA section 2).
REQUIRED_COLUMNS = ("Drug_ID", "Drug", "Y")

#: Columns the processed parquet carries. `smiles` is canonical; `smiles_raw` is kept so a drop
#: or a surprising value can be traced back to exactly what TDC supplied.
PROCESSED_COLUMNS = (
    "dataset",
    "drug_id",
    "smiles",
    "smiles_raw",
    "inchikey",
    "scaffold",
    "split",
    "y",
    "n_replicates",
)


@dataclass(frozen=True)
class Drop:
    """One rejected molecule and why. Serialised to ``paths.drop_log``."""

    dataset: str
    smiles: str
    reason: str


def _cfg(config: Any, key: str, default: Any = None) -> Any:
    """Read one key from a config object, whether it is an OmegaConf node, dict or dataclass.

    The pipeline is driven by Hydra, but the unit tests build plain dicts. Accepting both keeps
    the tests free of a Hydra dependency without the module caring which it was handed.
    """
    if isinstance(config, dict):
        return config.get(key, default)
    return getattr(config, key, default)


def _largest_organic_fragment(mol: Chem.Mol) -> Chem.Mol | None:
    """Return the largest carbon-containing fragment, or None if no fragment has carbon.

    A measured property belongs to the parent compound, not to its sodium. "Largest" is by heavy
    atom count; ties keep the first, which is stable because RDKit returns fragments in a
    deterministic order for a given input.
    """
    fragments = Chem.GetMolFrags(mol, asMols=True, sanitizeFrags=False)
    if not fragments:
        return None
    organic = [f for f in fragments if any(a.GetSymbol() == "C" for a in f.GetAtoms())]
    if not organic:
        return None
    return max(organic, key=lambda f: f.GetNumHeavyAtoms())


def _count_organic_fragments(mol: Chem.Mol) -> int:
    """How many carbon-containing fragments remain. More than one is an unattributable mixture."""
    fragments = Chem.GetMolFrags(mol, asMols=True, sanitizeFrags=False)
    return sum(1 for f in fragments if any(a.GetSymbol() == "C" for a in f.GetAtoms()))


def neutralise_atoms(mol: Chem.Mol) -> Chem.Mol:
    """Neutralise charges whose neutral form is unambiguous, in place on a copy.

    Only atoms carrying a charge with no adjacent counter-charge are touched, so zwitterions and
    quaternary nitrogens survive untouched -- neutralising those would invent a species that does
    not exist at physiological pH.
    """
    if _NEUTRALISE_PATTERN is None:  # pragma: no cover - SMARTS is a module constant
        return mol
    matches = mol.GetSubstructMatches(_NEUTRALISE_PATTERN)
    if not matches:
        return mol
    out = Chem.Mol(mol)
    for (index,) in matches:
        atom = out.GetAtomWithIdx(index)
        charge = atom.GetFormalCharge()
        hydrogens = atom.GetTotalNumHs()
        atom.SetFormalCharge(0)
        atom.SetNumExplicitHs(max(hydrogens - charge, 0))
        atom.UpdatePropertyCache(strict=False)
    return out


def bemis_murcko_scaffold(mol: Chem.Mol, *, empty_as_singleton: bool, key: str) -> str:
    """The Bemis-Murcko scaffold as canonical SMILES.

    Acyclic molecules have an empty Murcko scaffold. Grouping every one of them under ``""``
    would put all acyclic compounds in a single split, so each is given its own scaffold keyed by
    its InChIKey when ``empty_as_singleton`` is set.
    """
    try:
        scaffold = MurckoScaffold.GetScaffoldForMol(mol)
        smiles = Chem.MolToSmiles(scaffold) if scaffold is not None else ""
    except (ValueError, RuntimeError):
        smiles = ""
    if not smiles and empty_as_singleton:
        return f"acyclic:{key}"
    return smiles


def _standardise_one(
    raw_smiles: str,
    *,
    config: object,
) -> tuple[Chem.Mol | None, str]:
    """Run one molecule through the structural steps. Returns (mol, reason); reason is "" if kept.

    Split out from :func:`clean_dataset` so each rejection reason is produced in exactly one
    place and can be unit-tested against a single SMILES.
    """
    if not isinstance(raw_smiles, str) or not raw_smiles.strip():
        return None, "empty_smiles"

    mol = Chem.MolFromSmiles(raw_smiles, sanitize=False)
    if mol is None:
        return None, "unparseable_smiles"

    if _cfg(config, "sanitise", True):
        try:
            Chem.SanitizeMol(mol)
        except (ValueError, RuntimeError):
            return None, "sanitisation_failed"

    if _cfg(config, "strip_salts", True):
        stripped = _largest_organic_fragment(mol)
        if stripped is None:
            return None, "no_organic_fragment"
        mol = stripped

    if _cfg(config, "drop_multi_fragment", True) and _count_organic_fragments(mol) > 1:
        return None, "multi_fragment_mixture"

    if _cfg(config, "neutralise", True):
        mol = neutralise_atoms(mol)

    # Re-sanitise after structural edits: stripping and neutralising both change valences, and an
    # unsanitised molecule gives wrong aromaticity and ring membership to every featuriser.
    try:
        Chem.SanitizeMol(mol)
    except (ValueError, RuntimeError):
        return None, "sanitisation_failed_after_standardisation"

    heavy = mol.GetNumHeavyAtoms()
    if heavy < int(_cfg(config, "min_heavy_atoms", 3)):
        return None, "too_few_heavy_atoms"
    if heavy > int(_cfg(config, "max_heavy_atoms", 150)):
        return None, "too_many_heavy_atoms"

    allowed = _cfg(config, "allowed_elements", None)
    if allowed:
        allowed_set = {str(symbol) for symbol in allowed}
        present = {atom.GetSymbol() for atom in mol.GetAtoms()}
        if not present <= allowed_set:
            return None, "disallowed_element"

    return mol, ""


def _resolve_duplicates(
    frame: pd.DataFrame,
    *,
    dataset: str,
    task: str,
    aggregate: str,
    conflict_tolerance: float,
) -> tuple[pd.DataFrame, list[Drop]]:
    """Collapse rows sharing an InChIKey. Conflicts are reported, never silently resolved.

    Regression groups whose spread exceeds ``conflict_tolerance`` standard deviations of the whole
    endpoint are a genuine disagreement rather than replicate noise, so the group is dropped with
    a reason. Classification groups collapse by majority and drop ties, because a tie carries no
    information about which label is right.
    """
    drops: list[Drop] = []
    if frame.empty:
        return frame, drops

    spread_limit = conflict_tolerance * float(frame["y"].std(ddof=0) or 0.0)
    kept: list[dict[str, Any]] = []

    for _, group in frame.groupby("inchikey", sort=False):
        first: dict[str, Any] = {str(k): v for k, v in group.iloc[0].to_dict().items()}
        first["n_replicates"] = len(group)

        if len(group) == 1:
            kept.append(first)
            continue

        values = group["y"].to_numpy()

        if is_classification(task):
            counts = pd.Series(values).value_counts()
            if len(counts) > 1 and counts.iloc[0] == counts.iloc[1]:
                # One Drop per ROW, not per group. The drop log records every excluded row
                # (04-DATA section 8), and logging once per group leaves the rest of the group
                # unaccounted for -- which breaks the gate's row arithmetic.
                drops.extend(
                    Drop(dataset, str(row.smiles), f"duplicate_label_tie(n={len(group)})")
                    for row in group.itertuples(index=False)
                )
                continue
            first["y"] = float(counts.index[0])
            kept.append(first)
            continue

        spread = float(values.max() - values.min())
        if spread_limit > 0 and spread > spread_limit:
            drops.extend(
                Drop(
                    dataset,
                    str(row.smiles),
                    f"duplicate_label_conflict(spread={spread:.3g}>{spread_limit:.3g})",
                )
                for row in group.itertuples(index=False)
            )
            continue

        if aggregate == "drop":
            drops.extend(
                Drop(dataset, str(row.smiles), f"duplicate_dropped(n={len(group)})")
                for row in group.itertuples(index=False)
            )
            continue

        first["y"] = float(
            pd.Series(values).mean() if aggregate == "mean" else pd.Series(values).median()
        )
        kept.append(first)

    resolved = pd.DataFrame(kept, columns=[*frame.columns.tolist(), "n_replicates"])
    # A frame built from an empty list loses its dtypes; restore the one the rest of the
    # pipeline relies on so an all-dropped endpoint still concatenates cleanly.
    if resolved.empty:
        resolved = resolved.astype({"y": "float64"})
    return resolved, drops


def clean_dataset(
    frame: pd.DataFrame,
    *,
    config: Any,
    dataset: str,
    task: str = "regression",
) -> tuple[pd.DataFrame, list[Drop]]:
    """Clean one endpoint. Returns the surviving rows and the drops, never a silent subset.

    ``frame`` carries the raw TDC columns plus a ``split`` column tagging each row ``train_val``
    or ``test``. Deduplication is per split, so a molecule measured in both partitions is NOT
    merged away -- that would hide a leak the gate exists to catch.
    """
    missing = [c for c in REQUIRED_COLUMNS if c not in frame.columns]
    if missing:
        raise ValueError(f"{dataset}: missing required column(s) {missing}")
    if "split" not in frame.columns:
        raise ValueError(f"{dataset}: frame must carry a `split` column before cleaning")

    drops: list[Drop] = []
    rows: list[dict[str, Any]] = []

    for record in frame.itertuples(index=False):
        raw = str(record.Drug)
        mol, reason = _standardise_one(raw, config=config)
        if mol is None:
            drops.append(Drop(dataset, str(raw), reason))
            continue

        canonical = Chem.MolToSmiles(mol) if _cfg(config, "canonicalise", True) else raw
        key = Chem.MolToInchiKey(mol) if _cfg(config, "inchikey", True) else canonical
        if not key:
            drops.append(Drop(dataset, str(raw), "inchikey_failed"))
            continue

        rows.append(
            {
                "dataset": dataset,
                "drug_id": str(record.Drug_ID),
                "smiles": canonical,
                "smiles_raw": str(raw),
                "inchikey": key,
                "scaffold": bemis_murcko_scaffold(
                    mol,
                    empty_as_singleton=bool(_cfg(config, "empty_scaffold_as_singleton", True)),
                    key=str(key),
                ),
                "split": str(record.split),
                "y": float(record.Y),  # type: ignore[arg-type]
            }
        )

    cleaned = pd.DataFrame(rows, columns=[c for c in PROCESSED_COLUMNS if c != "n_replicates"])

    if _cfg(config, "deduplicate", True) and not cleaned.empty:
        parts: list[pd.DataFrame] = []
        for split_name, part in cleaned.groupby("split", sort=False):
            resolved, part_drops = _resolve_duplicates(
                part,
                dataset=dataset,
                task=task,
                aggregate=str(_cfg(config, "aggregate", "median")),
                conflict_tolerance=float(_cfg(config, "conflict_tolerance", 2.0)),
            )
            logger.debug("%s/%s: %d -> %d rows", dataset, split_name, len(part), len(resolved))
            parts.append(resolved)
            drops.extend(part_drops)
        cleaned = pd.concat(parts, ignore_index=True) if parts else cleaned
    else:
        cleaned["n_replicates"] = 1

    cleaned = cleaned.reindex(columns=list(PROCESSED_COLUMNS))
    return cleaned, drops


def resolve_cross_split_duplicates(
    cleaned: pd.DataFrame,
    *,
    dataset: str,
    policy: str = "drop_from_train",
) -> tuple[pd.DataFrame, list[Drop]]:
    """Handle molecules that standardisation made identical across the TDC split boundary.

    TDC supplies these as distinct SMILES -- a tautomer, a protonation variant, or a parent
    alongside one of its salts -- so at raw-SMILES level there is no overlap. Collapsing them is
    our doing, which is why the policy lives in the clean config and the affected rows are logged
    rather than quietly removed.

    Under ``drop_from_train`` the TEST row survives untouched. The test set is what comparability
    with the published leaderboard rests on (CLAUDE.md section 2), and removing a training
    molecule can only lower our score, never flatter it.
    """
    train_keys = set(cleaned.loc[cleaned["split"] == "train_val", "inchikey"])
    test_keys = set(cleaned.loc[cleaned["split"] == "test", "inchikey"])
    overlap = train_keys & test_keys
    if not overlap:
        return cleaned, []

    if policy == "keep":
        logger.warning(
            "%s: keeping %d molecule(s) present in BOTH train_val and test. This is a leak and "
            "every metric for this endpoint is inflated.",
            dataset,
            len(overlap),
        )
        return cleaned, []

    if policy == "fail":
        raise ValueError(
            f"{dataset}: {len(overlap)} molecule(s) appear in both train_val and test after "
            f"standardisation, e.g. {sorted(overlap)[:5]}. Set clean.cross_split_duplicates to "
            f"'drop_from_train' to remove the training-side copy."
        )

    if policy != "drop_from_train":
        raise ValueError(
            f"unknown clean.cross_split_duplicates policy {policy!r}; expected one of "
            f"'drop_from_train', 'fail', 'keep'"
        )

    doomed = (cleaned["split"] == "train_val") & cleaned["inchikey"].isin(overlap)
    drops = [
        Drop(dataset, str(row.smiles), "cross_split_duplicate_removed_from_train")
        for row in cleaned.loc[doomed].itertuples(index=False)
    ]
    logger.info(
        "%s: removed %d training row(s) whose molecule also appears in test after standardisation",
        dataset,
        int(doomed.sum()),
    )
    return cleaned.loc[~doomed].reset_index(drop=True), drops


def assert_no_leakage(cleaned: pd.DataFrame, *, dataset: str) -> None:
    """Fail the pipeline if any InChIKey appears in both partitions (04-DATA section 6, step 8).

    This is an assertion, not a warning. A molecule in both train and test makes every metric for
    that endpoint meaningless, and a pipeline that continues past it produces numbers that look
    fine and are not.
    """
    train_keys = set(cleaned.loc[cleaned["split"] == "train_val", "inchikey"])
    test_keys = set(cleaned.loc[cleaned["split"] == "test", "inchikey"])
    overlap = train_keys & test_keys
    if overlap:
        sample = sorted(overlap)[:5]
        raise ValueError(
            f"{dataset}: {len(overlap)} InChIKey(s) appear in both train_val and test, e.g. "
            f"{sample}. The TDC split is scaffold-based and must not overlap; this indicates the "
            f"raw data or the cleaning step is wrong, and every metric computed from it would be "
            f"invalid."
        )


def write_drop_log(drops: Sequence[Drop], path: Path) -> str:
    """Append drops and return the log's content hash, recorded per run (R-4).

    The hash covers the whole log after the append, so a run's recorded hash identifies the exact
    drop history its features were built from. Appending rather than overwriting keeps the record
    across endpoints, since each is cleaned in its own invocation.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    new = pd.DataFrame([asdict(d) for d in drops], columns=["dataset", "smiles", "reason"])

    if path.exists():
        existing = pd.read_csv(path, dtype=str, keep_default_na=False)
        combined = pd.concat([existing, new], ignore_index=True) if not new.empty else existing
    else:
        combined = new

    combined.to_csv(path, index=False)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarise_drops(drops: Sequence[Drop]) -> pd.DataFrame:
    """Drop counts by dataset and reason -- the table the phase 1 gate calls "explainable"."""
    if not drops:
        return pd.DataFrame(columns=["dataset", "reason", "count"])
    frame = pd.DataFrame([asdict(d) for d in drops])
    return (
        frame.groupby(["dataset", "reason"], sort=True)
        .size()
        .reset_index(name="count")
        .sort_values(["dataset", "count"], ascending=[True, False], ignore_index=True)
    )
