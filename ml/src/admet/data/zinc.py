"""The ZINC-250k stage-1 corpus (04-DATA section 5, ADR-0014).

Unlabelled structures for self-supervised training of our own networks. Two rules govern this
module, and both are enforced rather than documented:

1. **Structures only.** The distributed file ships `logP`, `qed` and `SAS` columns beside the
   SMILES. Those are exactly the computed quantities CLAUDE.md section 1 forbids as labels -- they
   are deterministic RDKit functions of the same molecule, and training on them is the founding
   failure this project exists to avoid. They are dropped here, by name, and `load_corpus` refuses
   to return them.

2. **No contamination of the TDC test splits.** A stage-1 corpus that contains test molecules
   would let the encoder see them before evaluation. Overlap is checked by InChIKey -- not by
   SMILES string, which differs between equivalent forms -- and matches are excluded.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
from rdkit import Chem, RDLogger

logger = logging.getLogger(__name__)

#: Columns the distributed file carries that must never reach a model as a label.
FORBIDDEN_COLUMNS = ("logP", "qed", "SAS")

#: Where the download lands. Gitignored; the corpus is regenerable (19-DATA-LIFECYCLE).
DEFAULT_RAW = Path("data/zinc/raw/250k_rndm_zinc_drugs_clean_3.csv")

#: sha256 of the file this module was built against, recorded for provenance (R-2).
KNOWN_SHA256 = "35e3f1a52b1badc0697e373d73a18ad773f415936ff992f4c6baa2e067b3e6ae"

SOURCE_URL = (
    "https://raw.githubusercontent.com/aspuru-guzik-group/chemical_vae/"
    "master/models/zinc_properties/250k_rndm_zinc_drugs_clean_3.csv"
)


def read_raw(path: Path = DEFAULT_RAW) -> pd.DataFrame:
    """Read the distributed CSV, keeping the SMILES column and nothing else.

    The SMILES in this file carry trailing newlines inside their quoted fields, which is why the
    raw line count is roughly double the molecule count. Stripped here.
    """
    if not path.is_file():
        raise FileNotFoundError(
            f"{path} is missing. Download it from {SOURCE_URL} into its own directory."
        )

    frame = pd.read_csv(path)
    if "smiles" not in frame.columns:
        raise ValueError(f"{path} has no smiles column; found {list(frame.columns)}")

    present = [column for column in FORBIDDEN_COLUMNS if column in frame.columns]
    if present:
        # Logged, not silently dropped: someone reading the log should see that the file carried
        # computed properties and that this module refused them.
        logger.info(
            "dropping computed columns %s: they are RDKit functions of the molecule and may "
            "never be a training label (CLAUDE.md section 1)",
            present,
        )

    raw = [str(value).strip() for value in frame["smiles"]]
    return pd.DataFrame({"smiles_raw": raw})


def build_corpus(
    *,
    raw_path: Path = DEFAULT_RAW,
    processed_dir: Path,
    out_path: Path,
    limit: int | None = None,
) -> pd.DataFrame:
    """Canonicalise, deduplicate, and exclude anything overlapping a TDC test split.

    `processed_dir` holds the cleaned TDC endpoints. Every molecule marked `test` in any of them
    is excluded from the corpus by InChIKey.
    """
    frame = read_raw(raw_path)
    if limit is not None:
        frame = frame.head(limit)
    start = len(frame)

    canonical: list[str] = []
    keys: list[str] = []
    unparseable = 0
    # A quarter of a million parse attempts; RDKit's per-molecule complaints would bury the log.
    RDLogger.DisableLog("rdApp.*")
    try:
        for value in frame["smiles_raw"]:
            molecule = Chem.MolFromSmiles(value)
            if molecule is None or molecule.GetNumAtoms() == 0:
                # A corpus molecule that will not parse is dropped, not fatal: unlike a labelled
                # row, nothing downstream depends on this structure existing.
                unparseable += 1
                canonical.append("")
                keys.append("")
                continue
            canonical.append(str(Chem.MolToSmiles(molecule)))
            keys.append(str(Chem.MolToInchiKey(molecule)))
    finally:
        RDLogger.EnableLog("rdApp.*")

    frame["smiles"] = canonical
    frame["inchikey"] = keys
    frame = frame[frame["smiles"] != ""].reset_index(drop=True)

    before_dedup = len(frame)
    frame = frame.drop_duplicates(subset="inchikey", keep="first").reset_index(drop=True)
    duplicates = before_dedup - len(frame)

    test_keys = test_split_keys(processed_dir)
    overlapping = frame["inchikey"].isin(test_keys)
    excluded = int(overlapping.sum())
    frame = frame[~overlapping].reset_index(drop=True)

    logger.info(
        "zinc corpus: %d raw -> %d usable (%d unparseable, %d duplicates, "
        "%d excluded as TDC test molecules)",
        start,
        len(frame),
        unparseable,
        duplicates,
        excluded,
    )
    if excluded:
        logger.warning(
            "%d ZINC molecules appear in a TDC test split and were excluded. Stage-1 training on "
            "them would have shown the encoder test structures before evaluation.",
            excluded,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    result = frame[["smiles", "inchikey"]]
    result.to_parquet(out_path, index=False)
    logger.info("wrote %d molecules to %s", len(result), out_path)
    return result


def test_split_keys(processed_dir: Path) -> set[str]:
    """InChIKeys of every molecule in any TDC test split.

    By InChIKey rather than SMILES: the same molecule written two ways is two different strings
    and one identical key, and string comparison would miss exactly the overlap that matters.
    """
    keys: set[str] = set()
    files = sorted(Path(processed_dir).glob("*.parquet"))
    if not files:
        raise FileNotFoundError(
            f"no processed endpoints in {processed_dir}; run `admet data prepare` first"
        )

    for path in files:
        frame = pd.read_parquet(path)
        if "split" not in frame.columns:
            continue
        test = frame[frame["split"] == "test"]
        if "inchikey" not in test.columns:
            raise ValueError(f"{path} has no inchikey column; re-run `admet data prepare`")
        keys.update(str(value) for value in test["inchikey"].dropna())
    logger.info(
        "collected %d distinct test-split InChIKeys from %d endpoints", len(keys), len(files)
    )
    return keys


def load_corpus(path: Path) -> list[str]:
    """Read the built corpus back as a list of canonical SMILES.

    Returns strings, not a frame, so there is no column for a caller to mistake for a label.
    """
    frame = pd.read_parquet(path)
    forbidden = [column for column in FORBIDDEN_COLUMNS if column in frame.columns]
    if forbidden:
        raise ValueError(
            f"{path} carries computed columns {forbidden}; the corpus must hold structures only"
        )
    return [str(value) for value in frame["smiles"]]


__all__ = [
    "DEFAULT_RAW",
    "FORBIDDEN_COLUMNS",
    "KNOWN_SHA256",
    "SOURCE_URL",
    "build_corpus",
    "load_corpus",
    "read_raw",
    "test_split_keys",
]
