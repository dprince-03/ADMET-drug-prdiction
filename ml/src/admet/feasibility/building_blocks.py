"""The purchasability catalogue: what counts as a reactant you can simply buy.

Without a catalogue the model can only ever say `one_step_short`, since nothing is purchasable.
The catalogue is therefore part of the verdict, and swapping it changes the answer -- which is
why its provenance and size are recorded alongside any reported feasibility rate.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from pathlib import Path

from rdkit import Chem, RDLogger

logger = logging.getLogger(__name__)


def canonical_set(smiles: Iterable[str]) -> frozenset[str]:
    """Canonicalise a catalogue so membership tests compare molecules, not strings.

    `OCC` and `CCO` are the same molecule. Comparing raw strings would call a purchasable reactant
    unavailable purely because the catalogue wrote it differently, biasing every verdict towards
    `one_step_short` by an amount nobody could see.
    """
    RDLogger.DisableLog("rdApp.*")
    out: set[str] = set()
    unparseable = 0
    try:
        for entry in smiles:
            molecule = Chem.MolFromSmiles(entry)
            if molecule is None:
                unparseable += 1
                continue
            out.add(str(Chem.MolToSmiles(molecule)))
    finally:
        RDLogger.EnableLog("rdApp.*")

    if unparseable:
        logger.warning("%d catalogue entries did not parse and were skipped", unparseable)
    return frozenset(out)


def load_building_blocks(path: Path, *, column: str = "smiles") -> frozenset[str]:
    """Read a catalogue from a one-column text file, CSV or Parquet."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(
            f"{path} is missing. Without a building-block catalogue every verdict can only be "
            f"`one_step_short`; see docs/13-FEASIBILITY.md section 3."
        )

    if path.suffix == ".parquet":
        import pandas as pd

        # str() per value rather than .astype(str).tolist(), which pandas-stubs types
        # as list[bool].
        entries: list[str] = [str(value) for value in pd.read_parquet(path)[column]]
    elif path.suffix in {".csv", ".tsv"}:
        import pandas as pd

        separator = "\t" if path.suffix == ".tsv" else ","
        entries = [str(value) for value in pd.read_csv(path, sep=separator)[column]]
    else:
        entries = [
            stripped
            for line in path.read_text(encoding="utf-8").splitlines()
            if (stripped := line.strip())
        ]

    catalogue = canonical_set(entries)
    logger.info("building-block catalogue: %d entries from %s", len(catalogue), path)
    return catalogue


def from_zinc_corpus(path: Path) -> frozenset[str]:
    """Reuse the stage-1 ZINC corpus as a stand-in catalogue.

    A stand-in, and labelled as one: ZINC-250k is a drug-like screening library, not an in-stock
    reagent catalogue, so it contains molecules nobody sells and omits cheap reagents like acetic
    anhydride. A feasibility rate computed against it is a lower bound of unclear tightness, and
    must not be reported as a purchasability rate.
    """
    import pandas as pd

    frame = pd.read_parquet(path, columns=["smiles"])
    logger.warning(
        "using the ZINC stage-1 corpus as a stand-in catalogue; this is a screening library, "
        "not an in-stock reagent list"
    )
    return canonical_set(str(value) for value in frame["smiles"])


__all__ = ["canonical_set", "from_zinc_corpus", "load_building_blocks"]
