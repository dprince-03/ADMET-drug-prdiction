"""USPTO-50k ingestion and reaction parsing.

Reactions are split product -> reactants. Atom mapping is stripped before tokenisation: leaving
it in leaks the answer, because the mapping already states which product atom came from which
reactant.

The target of this model is a **reactant SMILES string** -- a real experimental observation of
what was combined to make something. It is never a synthesisability score. Regressing `sascorer`
would be the 2024 failure wearing a different hat: a deterministic RDKit function of the molecule,
predicted from that same molecule (CLAUDE.md section 1).
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from rdkit import Chem, RDLogger

from admet.feasibility.tokeniser import tokenise_reaction

logger = logging.getLogger(__name__)

#: Atom-map annotations, e.g. the ``:12`` in ``[CH3:12]``.
ATOM_MAP = re.compile(r":\d+(?=])")

#: Fractions for the split this module generates. See the warning in `load_uspto`.
SPLIT_FRACTIONS = (0.8, 0.1, 0.1)

#: The published per-split sizes of the canonical USPTO-50k partition. `assign_canonical_split`
#: must reproduce these exactly from the pinned CSV, which is what turns GLN's claim about where
#: its split comes from into a checked fact rather than a citation. See ADR-0015.
CANONICAL_SPLIT_SIZES = {"train": 40008, "valid": 5001, "test": 5007}

#: Rows in the canonical corpus. The size check above is only meaningful against the whole file:
#: applied to a subset it would reject every fixture, and skipping it silently on a subset would
#: let a truncated production file claim a partition it does not have. So the row count decides
#: which of the two the caller has, and `load_uspto` records a different rule name for each.
CANONICAL_CORPUS_ROWS = 50016

#: How a reaction is assigned to a split. "canonical" reproduces retrosim's `get_data.py`, which
#: is the partition published USPTO-50k top-k numbers are measured on. "product_hash" is this
#: project's own stricter rule; it guarantees no product spans train and test, which the canonical
#: partition does NOT, at the cost of comparability.
SPLIT_RULES = ("canonical", "product_hash")

#: Recorded -- not accepted as input -- when the canonical rule ran over something that is not the
#: canonical corpus, so the reproduction could not be verified. A model trained on this must never
#: claim comparability with published numbers, which is why it gets its own name rather than
#: passing as "canonical" with a warning nobody reads later.
CANONICAL_UNVERIFIED = "canonical_unverified"

#: 13-FEASIBILITY section 3: reactions with more than two reactants are rare and dominate the
#: error, so they are dropped rather than learned badly.
MAX_REACTANTS = 2

#: Longer than this is dropped, not truncated: a truncated SMILES is not a molecule.
MAX_TOKENS = 150

SOURCE_URL = (
    "https://raw.githubusercontent.com/connorcoley/retrosim/master/retrosim/data/data_processed.csv"
)

KNOWN_SHA256 = "7c24efb48d83469fde75ac2495d9d2b3e51017855d88df445bbc23aa135cb845"


@dataclass(frozen=True)
class Reaction:
    """One retrosynthesis example: given `product`, predict `reactants`."""

    reaction_id: str
    product: str
    reactants: str
    reaction_class: int
    split: str

    @property
    def n_reactants(self) -> int:
        return len(self.reactants.split("."))


def strip_atom_mapping(smiles: str) -> str:
    """Remove atom-map numbers.

    Not cosmetic. An atom-mapped product states which reactant atom each product atom came from,
    which is a large part of the answer the model is supposed to produce. Training on mapped
    strings yields a model that looks excellent and cannot work on a real molecule, which arrives
    unmapped.
    """
    return ATOM_MAP.sub("", smiles)


def canonicalise(smiles: str) -> str | None:
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None or molecule.GetNumAtoms() == 0:
        return None
    return str(Chem.MolToSmiles(molecule))


def assign_canonical_split(frame: pd.DataFrame) -> pd.Series:
    """The canonical USPTO-50k partition, reproduced from the raw CSV.

    Published USPTO-50k top-k numbers are measured on one specific partition. GLN (Dai et al.,
    NeurIPS 2019) states that its raw data and split are those of retrosim's
    ``retrosim/data/get_data.py``, which is the same distribution this project already downloads
    and pins by SHA-256. That file's ``split_data_df`` is called with no arguments, so
    ``shuffle=False``: no seed is set, nothing is shuffled, and the partition is a pure function
    of the CSV. It walks ``sorted(unique(class))``, takes each class's rows in file order, and
    cuts at ``int(0.8 * N)`` and ``int(0.9 * N)`` per class.

    Reproduced here rather than downloaded, because a split file in somebody's repository is an
    artefact with no provenance -- the same rule that sent the MiniMol reference values back to
    the paper. The reproduction is checked against `CANONICAL_SPLIT_SIZES` by its caller, so a
    silent drift in pandas' grouping or row order fails loudly instead of quietly producing a
    partition that is nearly canonical.

    This partition does NOT guarantee that a product appears in only one split -- it keys on the
    reaction row, not the molecule. That is a known property of the published benchmark and is
    measured, not asserted away, in `load_uspto`.
    """
    assignment = pd.Series("", index=frame.index, dtype="object")
    train_fraction, validation_fraction, _ = SPLIT_FRACTIONS
    for class_ in sorted(frame["class"].unique()):
        rows = frame.loc[frame["class"] == class_].index
        count = len(rows)
        train_end = int(train_fraction * count)
        validation_end = int((train_fraction + validation_fraction) * count)
        assignment.loc[rows[:train_end]] = "train"
        # retrosim writes "val"; this project's loaders use "valid" throughout.
        assignment.loc[rows[train_end:validation_end]] = "valid"
        assignment.loc[rows[validation_end:]] = "test"
    return assignment


def _assign_split(product: str) -> str:
    """Deterministic split from a hash of the PRODUCT.

    Keyed on the product, not the reaction id, so that every reaction making the same molecule
    lands in the same split. That makes 13-FEASIBILITY section 3 step 5 -- no product in both
    train and test -- true by construction rather than true if the check happens to pass. USPTO
    contains the same product reached by different routes, and splitting those across train and
    test would be the ADMET scaffold-leak in another costume.

    Hashed rather than taken in file order because the file is grouped by reaction class, so a
    positional split would put whole classes in test.
    """
    key = product.encode()
    bucket = int(hashlib.sha256(key).hexdigest()[:8], 16) / 0xFFFFFFFF
    train, validation, _ = SPLIT_FRACTIONS
    if bucket < train:
        return "train"
    if bucket < train + validation:
        return "valid"
    return "test"


def parse_reaction_smiles(rxn: str) -> tuple[str, str] | None:
    """`reactants>>product` into canonical, unmapped `(product, reactants)`.

    Returns None when either side will not parse. Note the ORDER of the return value: the source
    column reads left-to-right as reactants to product, and this model runs backwards.
    """
    parts = rxn.split(">>")
    if len(parts) != 2:
        return None

    reactant_side, product_side = parts
    # Agents, when a dataset carries them in the middle field, are dropped with the split above.
    product = canonicalise(strip_atom_mapping(product_side))
    reactants = canonicalise(strip_atom_mapping(reactant_side))
    if product is None or reactants is None:
        return None
    return product, reactants


def load_uspto(
    raw_dir: Path,
    *,
    drop_log: Path | None = None,
    split_rule: str = "canonical",
) -> pd.DataFrame:
    """Parse USPTO-50k into (product, reactants) pairs on the requested partition.

    `split_rule` is a trade-off with no free option, so it is a parameter rather than a constant:

    - ``"canonical"`` (default) reproduces the partition published top-k numbers are measured on,
      via `assign_canonical_split`, and verifies the reproduction against `CANONICAL_SPLIT_SIZES`.
      It makes the published comparison genuinely like-for-like, since the partition is then the
      only remaining difference. It does **not** guarantee that a product appears in one split
      only -- the canonical rule keys on the reaction row -- so train/test product overlap is
      measured and logged rather than asserted to be zero. Published baselines carry that same
      overlap, which is what keeps the comparison fair.
    - ``"product_hash"`` is this project's own stricter rule: 13-FEASIBILITY section 3 step 5, no
      product in both train and test, true by construction and asserted. Cleaner, and not
      comparable with any published number.

    Adopted 2026-12-28. Until then this function produced ``"product_hash"`` only, and its
    docstring said the retrosim distribution carries no split column. That is still true -- there
    is no column -- but it does not follow that the canonical split is unavailable: retrosim
    computes it deterministically from the file, so it can be reproduced rather than downloaded.
    """
    if split_rule not in SPLIT_RULES:
        raise ValueError(f"split_rule must be one of {SPLIT_RULES}, not {split_rule!r}")
    path = Path(raw_dir) / "uspto50k_retrosim.csv"
    if not path.is_file():
        raise FileNotFoundError(
            f"{path} is missing. Download it from {SOURCE_URL} into its own directory."
        )

    frame = pd.read_csv(path)
    required = {"rxn_smiles", "id"} | ({"class"} if split_rule == "canonical" else set())
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{path} is missing column(s) {sorted(missing)}")

    # Assigned on the RAW frame, in file order, before any row is dropped: the published
    # partition is defined over all 50,016 rows, so computing it after filtering would shift
    # every per-class cut and produce a partition that is merely close to the canonical one.
    canonical: pd.Series | None = None
    recorded_rule = split_rule
    if split_rule == "canonical":
        canonical = assign_canonical_split(frame)
        reproduced = {name: int(count) for name, count in canonical.value_counts().items()}
        if len(frame) == CANONICAL_CORPUS_ROWS:
            if reproduced != CANONICAL_SPLIT_SIZES:
                raise ValueError(
                    f"the canonical split did not reproduce: got {reproduced}, expected "
                    f"{CANONICAL_SPLIT_SIZES}. The partition is only usable for comparison with "
                    f"published numbers if it reproduces exactly; see ADR-0015."
                )
            logger.info("canonical split reproduced exactly: %s", reproduced)
        else:
            # Not the canonical corpus, so there is nothing to reproduce. The rule still applies
            # and the split is still deterministic -- it is simply not the published partition,
            # and the recorded name says so rather than leaving a reader to infer it.
            recorded_rule = CANONICAL_UNVERIFIED
            logger.warning(
                "%d rows, not the canonical corpus's %d: the canonical RULE was applied but the "
                "published partition was NOT reproduced, so top-k from this data is not "
                "comparable with published numbers. Recorded as %r.",
                len(frame),
                CANONICAL_CORPUS_ROWS,
                recorded_rule,
            )

    RDLogger.DisableLog("rdApp.*")
    rows: list[Reaction] = []
    # 13-FEASIBILITY section 3 step 6: every drop is counted and written out, so a shrinking
    # dataset is visible in a file rather than inferred from a row count that looks plausible.
    drops = {
        "unparseable": 0,
        "degenerate": 0,
        "too_many_reactants": 0,
        "too_long": 0,
        "duplicate": 0,
    }
    seen: set[tuple[str, str]] = set()

    try:
        for position, record in zip(frame.index, frame.to_dict("records"), strict=True):
            parsed = parse_reaction_smiles(str(record["rxn_smiles"]))
            if parsed is None:
                drops["unparseable"] += 1
                continue
            product, reactants = parsed

            if product == reactants:
                # A "reaction" whose product equals its reactants teaches the model to copy its
                # input, which is the single easiest way to score well and learn nothing.
                drops["degenerate"] += 1
                continue

            if len(reactants.split(".")) > MAX_REACTANTS:
                drops["too_many_reactants"] += 1
                continue

            if (
                len(tokenise_reaction(product)) > MAX_TOKENS
                or len(tokenise_reaction(reactants)) > MAX_TOKENS
            ):
                # Dropped, never truncated. A truncated SMILES is not a molecule.
                drops["too_long"] += 1
                continue

            key = (product, reactants)
            if key in seen:
                drops["duplicate"] += 1
                continue
            seen.add(key)

            rows.append(
                Reaction(
                    reaction_id=str(record["id"]),
                    product=product,
                    reactants=reactants,
                    reaction_class=int(record.get("class", 0) or 0),
                    split=(
                        str(canonical.loc[position])
                        if canonical is not None
                        else _assign_split(product)
                    ),
                )
            )
    finally:
        RDLogger.EnableLog("rdApp.*")

    columns = ["reaction_id", "product", "reactants", "reaction_class", "split"]
    # An all-dropped input yields a frame with no columns at all, and the checks below would
    # then fail on a missing key rather than report an empty result.
    result = pd.DataFrame([vars(row) for row in rows], columns=columns)
    result["split_rule"] = recorded_rule

    # Step 5. Under "product_hash" this cannot fail, which is exactly why it is asserted: a later
    # change to that rule which reintroduced the leak would be caught here and not in the results.
    # Under "canonical" it CAN fail and is expected to -- the published partition keys on the
    # reaction row, so routes to the same molecule do straddle it. Raising there would make the
    # published partition unusable, and silently passing would hide a real contamination, so it
    # is measured and reported instead. Published baselines are measured on the same overlap.
    train_products = set(result.loc[result["split"] == "train", "product"])
    test_products = set(result.loc[result["split"] == "test", "product"])
    overlap = train_products & test_products
    if overlap and recorded_rule == "product_hash":
        raise ValueError(
            f"{len(overlap)} product(s) appear in both train and test, e.g. "
            f"{sorted(overlap)[:3]}. The split must not separate routes to the same molecule."
        )
    if overlap:
        logger.warning(
            "canonical partition: %d product(s) appear in both train and test (%.2f%% of %d "
            "distinct test products). This is a property of the published benchmark, not of "
            "this pipeline; it inflates top-k for those products, and it inflates published "
            "baselines by the same mechanism.",
            len(overlap),
            100.0 * len(overlap) / max(len(test_products), 1),
            len(test_products),
        )

    if drop_log is not None:
        drop_log.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(
            [{"reason": reason, "count": count} for reason, count in drops.items()]
            + [{"reason": "kept", "count": len(result)}]
        ).to_csv(drop_log, index=False)
        logger.info("drop counts written to %s", drop_log)

    logger.info(
        "USPTO-50k: %d raw -> %d usable; drops %s; split %s",
        len(frame),
        len(result),
        {reason: count for reason, count in drops.items() if count},
        result["split"].value_counts().to_dict(),
    )
    return result


def write_processed(frame: pd.DataFrame, out_path: Path) -> Path:
    """Write the parsed reactions, and assert the target is not a scalar."""
    if "reactants" not in frame.columns:
        raise ValueError("a feasibility record must carry a `reactants` target column")
    if pd.api.types.is_numeric_dtype(frame["reactants"]):
        raise ValueError(
            "the feasibility target is numeric; it must be reactant SMILES, never a "
            "synthesisability score (CLAUDE.md section 1)"
        )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out_path, index=False)
    logger.info("wrote %d reactions to %s", len(frame), out_path)
    return out_path


__all__ = [
    "ATOM_MAP",
    "CANONICAL_CORPUS_ROWS",
    "CANONICAL_SPLIT_SIZES",
    "CANONICAL_UNVERIFIED",
    "KNOWN_SHA256",
    "SOURCE_URL",
    "SPLIT_RULES",
    "Reaction",
    "assign_canonical_split",
    "canonicalise",
    "load_uspto",
    "parse_reaction_smiles",
    "strip_atom_mapping",
    "write_processed",
]
