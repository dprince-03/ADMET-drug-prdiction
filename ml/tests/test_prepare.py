"""The featurised layer round-trips, and the folds it hands back are disjoint.

Phase 1 writes features to disk once (04-DATA section 9). A layer that cannot be read back, or
whose folds silently overlap, would hand every downstream phase a problem that only shows up as a
suspiciously good metric.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import yaml

from admet.data.prepare import PrepareReport, load_fold, prepare_dataset

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = Path(__file__).resolve().parents[1] / "configs"
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
FEATURISED = ROOT / "data" / "featurised"

needs_prepared = pytest.mark.skipif(
    not (FEATURISED / "caco2_wang" / "seed0").is_dir(),
    reason="run `admet data prepare` first; the featurised layer is gitignored",
)


@needs_prepared
def test_folds_round_trip() -> None:
    """Every array in a fold must have the same length as the fold itself."""
    fold = load_fold(
        "caco2_wang", split="train", featurised_dir=FEATURISED, processed_dir=PROCESSED, seed=0
    )
    n = len(fold)
    assert n > 0
    assert len(fold.graphs) == n
    assert fold.fingerprints.shape[0] == n
    assert fold.descriptors.shape[0] == n
    assert fold.token_ids.shape[0] == n
    assert fold.token_mask.shape[0] == n
    assert fold.y.shape[0] == n


@needs_prepared
def test_folds_are_disjoint() -> None:
    """No molecule may appear in two folds of the same seed."""
    folds = {
        split: load_fold(
            "caco2_wang",
            split=split,
            featurised_dir=FEATURISED,
            processed_dir=PROCESSED,
            seed=0,
        )
        for split in ("train", "val", "test")
    }
    train, val, test = (set(f.smiles) for f in folds.values())
    assert not train & val
    assert not train & test
    assert not val & test


@needs_prepared
def test_fold_indices_cover_every_row_exactly_once() -> None:
    """The three folds must partition the processed rows -- no gaps, no repeats."""
    index = json.loads((FEATURISED / "caco2_wang" / "seed0" / "fold_index.json").read_text())
    positions = index["train"] + index["val"] + index["test"]
    assert len(positions) == len(set(positions)), "a row appears in more than one fold"

    import pandas as pd

    rows = len(pd.read_parquet(PROCESSED / "caco2_wang.parquet"))
    assert sorted(positions) == list(range(rows))


@needs_prepared
def test_graph_matches_its_smiles() -> None:
    """The stored graph must belong to the molecule the row says it does.

    An off-by-one in the index arithmetic would pair every graph with the wrong label, which no
    shape check would catch and which would look like a model that simply does not learn.
    """
    fold = load_fold(
        "caco2_wang", split="test", featurised_dir=FEATURISED, processed_dir=PROCESSED, seed=0
    )
    for position in (0, len(fold) // 2, len(fold) - 1):
        assert fold.graphs[position]["smiles"] == fold.smiles[position]


@needs_prepared
def test_descriptors_are_scaled_on_the_train_fold() -> None:
    """The train fold standardises to about N(0,1); test does not, because it was not fitted on."""
    train = load_fold(
        "caco2_wang", split="train", featurised_dir=FEATURISED, processed_dir=PROCESSED, seed=0
    )
    assert np.abs(train.descriptors.mean()) < 0.05
    assert np.isfinite(train.descriptors).all()


@needs_prepared
def test_unknown_split_is_refused() -> None:
    with pytest.raises(ValueError, match="train, val or test"):
        load_fold(
            "caco2_wang",
            split="train_val",
            featurised_dir=FEATURISED,
            processed_dir=PROCESSED,
            seed=0,
        )


def test_report_reconciliation_is_checked() -> None:
    """The report knows whether its own arithmetic closes."""
    good = PrepareReport(
        dataset="d",
        raw_rows=100,
        dropped=5,
        merged=5,
        cleaned_rows=90,
        train_rows=60,
        val_rows=10,
        test_rows=20,
        vocab_size=30,
        descriptor_columns=190,
        truncated=0,
        drop_log_hash="x",
    )
    assert good.reconciles()

    bad = PrepareReport(**{**good.__dict__, "dropped": 4})
    assert not bad.reconciles()


@pytest.mark.slow
@pytest.mark.skipif(
    not (RAW / "admet_group" / "dili").is_dir(),
    reason="raw layer absent; run `admet data download`",
)
def test_prepare_is_deterministic(tmp_path: Path) -> None:
    """The same endpoint and seed must produce byte-identical token ids and fold indices.

    Reproducibility is a phase 1 property, not something to establish later: if featurisation
    varies run to run, nothing downstream can be compared with anything.
    """
    clean_cfg = yaml.safe_load((CONFIG_DIR / "clean" / "default.yaml").read_text())
    featuriser_cfg = yaml.safe_load((CONFIG_DIR / "featuriser" / "default.yaml").read_text())

    reports = []
    for run in ("a", "b"):
        reports.append(
            prepare_dataset(
                "dili",
                raw_dir=RAW,
                processed_dir=tmp_path / run / "processed",
                featurised_dir=tmp_path / run / "featurised",
                drop_log=tmp_path / run / "drops.csv",
                clean_cfg=clean_cfg,
                featuriser_cfg=featuriser_cfg,
                task="classification",
                seed=0,
                val_fraction=0.1,
            )
        )

    assert reports[0].cleaned_rows == reports[1].cleaned_rows
    assert reports[0].train_rows == reports[1].train_rows
    assert reports[0].vocab_size == reports[1].vocab_size

    first = np.load(tmp_path / "a" / "featurised" / "dili" / "seed0" / "token_ids.npy")
    second = np.load(tmp_path / "b" / "featurised" / "dili" / "seed0" / "token_ids.npy")
    assert np.array_equal(first, second)

    index_a = (tmp_path / "a" / "featurised" / "dili" / "seed0" / "fold_index.json").read_text()
    index_b = (tmp_path / "b" / "featurised" / "dili" / "seed0" / "fold_index.json").read_text()
    assert index_a == index_b
