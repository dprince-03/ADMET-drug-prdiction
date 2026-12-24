"""Scaffold leaking between train and test.

Phase 1 gate: no InChIKey appears in both train and test for any of the 22 datasets. The TDC
split is used exactly as supplied, so a violation here means the pipeline corrupted it, not that
the benchmark is wrong.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from admet.data.splits import inchikey_overlap, scaffold_split

PROCESSED = Path(__file__).resolve().parents[2] / "data" / "processed"
RAW = Path(__file__).resolve().parents[2] / "data" / "raw" / "admet_group"

#: These tests read the prepared layer. Skipping rather than failing when it is absent keeps a
#: fresh clone's suite green: `admet data prepare` is a prerequisite, not a bug.
needs_processed = pytest.mark.skipif(
    not PROCESSED.is_dir() or not any(PROCESSED.glob("*.parquet")),
    reason="run `admet data prepare` first; the processed layer is gitignored",
)


def _processed_datasets() -> list[Path]:
    return sorted(PROCESSED.glob("*.parquet")) if PROCESSED.is_dir() else []


@needs_processed
def test_no_inchikey_in_both_train_and_test() -> None:
    """Checked for all 22 datasets. The gate condition, as a test."""
    offenders = {}
    for path in _processed_datasets():
        frame = pd.read_parquet(path, columns=["inchikey", "split"])
        overlap = inchikey_overlap(
            frame[frame["split"] == "train_val"], frame[frame["split"] == "test"]
        )
        if overlap:
            offenders[path.stem] = len(overlap)
    assert not offenders, f"InChIKey present in both splits: {offenders}"


@needs_processed
def test_all_22_endpoints_are_present() -> None:
    """A pipeline that silently skipped an endpoint would still pass every other check."""
    assert len(_processed_datasets()) == 22


@needs_processed
def test_validation_split_is_scaffold_disjoint() -> None:
    """No Bemis-Murcko scaffold spans the train/validation boundary."""
    for path in _processed_datasets():
        frame = pd.read_parquet(path)
        train_val = frame[frame["split"] == "train_val"].reset_index(drop=True)
        train, validation = scaffold_split(train_val, val_fraction=0.1, seed=0)

        shared = set(train["scaffold"]) & set(validation["scaffold"])
        assert not shared, f"{path.stem}: {len(shared)} scaffold(s) span train/validation"
        # The carve-out must not quietly consume the training set.
        assert len(train) + len(validation) == len(train_val)


@needs_processed
def test_tdc_split_is_not_resplit() -> None:
    """Row counts must match what the benchmark group supplied, exactly.

    Cleaning removes rows, so the processed counts are smaller. What must hold is that no row
    CHANGED SIDE: every processed test row traces to a molecule the test CSV supplied.
    """
    for path in _processed_datasets():
        frame = pd.read_parquet(path, columns=["smiles_raw", "split"])
        for split in ("train_val", "test"):
            supplied = set(pd.read_csv(RAW / path.stem / f"{split}.csv")["Drug"])
            ours = set(frame.loc[frame["split"] == split, "smiles_raw"])
            stray = ours - supplied
            assert not stray, (
                f"{path.stem}/{split}: {len(stray)} row(s) are not in the supplied CSV -- "
                f"the official split has been altered"
            )


def test_scaffold_split_is_seed_dependent() -> None:
    """Two seeds must give different validation sets, or the 5-seed protocol measures nothing.

    A split ordered deterministically (largest group first, say) would hand every seed the
    identical partition, and the reported standard deviation would cover weight initialisation
    alone -- understating the real spread.
    """
    frame = pd.DataFrame(
        {
            "inchikey": [f"KEY{i}" for i in range(60)],
            "scaffold": [f"S{i // 2}" for i in range(60)],
            "y": [float(i) for i in range(60)],
        }
    )
    _, val_a = scaffold_split(frame, val_fraction=0.2, seed=0)
    _, val_b = scaffold_split(frame, val_fraction=0.2, seed=1)
    assert set(val_a["inchikey"]) != set(val_b["inchikey"])


def test_scaffold_split_is_reproducible() -> None:
    """The same seed must give the identical split, or nothing downstream is reproducible."""
    frame = pd.DataFrame(
        {
            "inchikey": [f"KEY{i}" for i in range(60)],
            "scaffold": [f"S{i // 2}" for i in range(60)],
            "y": [float(i) for i in range(60)],
        }
    )
    first_train, first_val = scaffold_split(frame, val_fraction=0.2, seed=7)
    second_train, second_val = scaffold_split(frame, val_fraction=0.2, seed=7)
    assert list(first_val["inchikey"]) == list(second_val["inchikey"])
    assert list(first_train["inchikey"]) == list(second_train["inchikey"])


def test_scaffold_split_rejects_an_impossible_fraction() -> None:
    frame = pd.DataFrame({"inchikey": ["A"], "scaffold": ["S"], "y": [1.0]})
    with pytest.raises(ValueError, match="val_fraction"):
        scaffold_split(frame, val_fraction=1.5, seed=0)


def test_inchikey_overlap_requires_the_column() -> None:
    """A missing column must raise rather than silently reporting no overlap."""
    with pytest.raises(ValueError, match="inchikey"):
        inchikey_overlap(pd.DataFrame({"a": [1]}), pd.DataFrame({"a": [1]}))
