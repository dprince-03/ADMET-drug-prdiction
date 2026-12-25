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

#: 13-FEASIBILITY section 3: reactions with more than two reactants are rare and dominate the
#: error, so they are dropped rather than learned badly.
MAX_REACTANTS = 2

#: Longer than this is dropped, not truncated: a truncated SMILES is not a molecule.
MAX_TOKENS = 150

SOURCE_URL = (
    "https://raw.githubusercontent.com/connorcoley/retrosim/master/"
    "retrosim/data/data_processed.csv"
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


def load_uspto(raw_dir: Path, *, drop_log: Path | None = None) -> pd.DataFrame:
    """Parse USPTO-50k into (product, reactants) pairs with the canonical split.

    .. warning::

       The split generated here is **this project's own**, hashed from the reaction id, because
       the retrosim distribution carries no split column. It is therefore **not** the canonical
       Liu et al. / GLN partition that published USPTO-50k top-k numbers use, and a top-1
       accuracy from it is not directly comparable with those papers. Said plainly here rather
       than discovered later: the same discipline that makes this project use TDC's own ADMET
       splits unmodified (CLAUDE.md section 2) applies, and the canonical reaction split should
       be adopted if these numbers are ever to be compared.
    """
    path = Path(raw_dir) / "uspto50k_retrosim.csv"
    if not path.is_file():
        raise FileNotFoundError(
            f"{path} is missing. Download it from {SOURCE_URL} into its own directory."
        )

    frame = pd.read_csv(path)
    required = {"rxn_smiles", "id"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{path} is missing column(s) {sorted(missing)}")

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
        for record in frame.to_dict("records"):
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
                    split=_assign_split(product),
                )
            )
    finally:
        RDLogger.EnableLog("rdApp.*")

    columns = ["reaction_id", "product", "reactants", "reaction_class", "split"]
    # An all-dropped input yields a frame with no columns at all, and the checks below would
    # then fail on a missing key rather than report an empty result.
    result = pd.DataFrame([vars(row) for row in rows], columns=columns)

    # Step 5, verified rather than assumed. _assign_split keys on the product so this cannot
    # fail, which is exactly why it is asserted: a later change to the split rule that
    # reintroduced the leak would be caught here and not in the results.
    train_products = set(result.loc[result["split"] == "train", "product"])
    test_products = set(result.loc[result["split"] == "test", "product"])
    overlap = train_products & test_products
    if overlap:
        raise ValueError(
            f"{len(overlap)} product(s) appear in both train and test, e.g. "
            f"{sorted(overlap)[:3]}. The split must not separate routes to the same molecule."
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
    "KNOWN_SHA256",
    "SOURCE_URL",
    "Reaction",
    "canonicalise",
    "load_uspto",
    "parse_reaction_smiles",
    "strip_atom_mapping",
    "write_processed",
]
