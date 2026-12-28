"""Applicability domain: per-endpoint Tanimoto banding (ADR-0010)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from admet.eval.applicability import (
    BANDS,
    DomainVerdict,
    assess,
    band_for,
    calibrate,
    load_thresholds,
    save_thresholds,
    tanimoto_to_set,
)


def _bits(*rows: list[int]) -> np.ndarray:
    return np.array(rows, dtype=np.uint8)


def test_identical_fingerprints_are_similarity_one() -> None:
    reference = _bits([1, 1, 0, 0], [0, 0, 1, 1])
    assert tanimoto_to_set(np.array([1, 1, 0, 0], dtype=np.uint8), reference)[0] == 1.0


def test_disjoint_fingerprints_are_zero() -> None:
    reference = _bits([0, 0, 1, 1])
    assert tanimoto_to_set(np.array([1, 1, 0, 0], dtype=np.uint8), reference)[0] == 0.0


def test_half_overlap_is_one_third() -> None:
    """|A n B| / |A u B| = 1/3 for two bits each sharing one."""
    reference = _bits([1, 0, 1, 0])
    value = tanimoto_to_set(np.array([1, 1, 0, 0], dtype=np.uint8), reference)[0]
    assert value == pytest.approx(1 / 3)


def test_an_empty_fingerprint_is_zero_not_nan() -> None:
    """0/0 must not propagate a nan into a user-facing similarity."""
    value = tanimoto_to_set(np.zeros(4, dtype=np.uint8), _bits([0, 0, 0, 0]))[0]
    assert value == 0.0
    assert not np.isnan(value)


def test_stored_fingerprint_shape_is_flattened() -> None:
    """The featuriser stores (n, 1, 32, 64); the bits are the same 2048."""
    reference = np.zeros((3, 1, 4, 2), dtype=np.uint8)
    reference[0, 0, 0, 0] = 1
    query = np.zeros((1, 4, 2), dtype=np.uint8)
    query[0, 0, 0] = 1
    assert tanimoto_to_set(query, reference)[0] == 1.0


def test_a_width_mismatch_is_refused() -> None:
    with pytest.raises(ValueError, match="width mismatch"):
        tanimoto_to_set(np.ones(4, dtype=np.uint8), np.ones((2, 8), dtype=np.uint8))


def test_calibration_excludes_self_similarity() -> None:
    """Including it would make every endpoint's threshold 1.0 and every band meaningless."""
    generator = np.random.default_rng(0)
    fingerprints = (generator.random((40, 64)) > 0.8).astype(np.uint8)
    thresholds = calibrate("synthetic", train_fingerprints=fingerprints)
    assert thresholds["in"] < 1.0


def test_calibration_differs_between_a_tight_and_a_diverse_set() -> None:
    """ADR-0010's claim: 475 molecules and 13,130 have different notions of "similar"."""
    generator = np.random.default_rng(1)
    base = (generator.random(64) > 0.5).astype(np.uint8)
    # A congeneric series: every member one bit from the base.
    tight = np.tile(base, (30, 1))
    for row in range(30):
        tight[row, row % 64] ^= 1
    diverse = (generator.random((30, 64)) > 0.5).astype(np.uint8)

    assert (
        calibrate("tight", train_fingerprints=tight)["in"]
        > calibrate("diverse", train_fingerprints=diverse)["in"]
    )


def test_calibration_refuses_a_single_molecule() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        calibrate("tiny", train_fingerprints=np.ones((1, 8), dtype=np.uint8))


def test_bands_are_ordered_by_similarity() -> None:
    thresholds = {"in": 0.6, "out": 0.3, "n_train": 100.0}
    assert band_for(0.9, thresholds) == "in"
    assert band_for(0.45, thresholds) == "edge"
    assert band_for(0.1, thresholds) == "out"
    assert set(BANDS) == {"in", "edge", "out"}


def test_assess_reports_the_number_not_only_the_band() -> None:
    """ADR-0010 surfaces the Tanimoto value, so a user can see a 0.31 "edge" for what it is."""
    reference = _bits([1, 1, 0, 0], [0, 0, 1, 1])
    verdict = assess(
        np.array([1, 1, 0, 0], dtype=np.uint8),
        train_fingerprints=reference,
        thresholds={"in": 0.6, "out": 0.3, "n_train": 2.0},
    )
    assert isinstance(verdict, DomainVerdict)
    assert verdict.similarity == 1.0
    assert "similarity" in verdict.as_dict()


def test_thresholds_survive_a_round_trip(tmp_path: Path) -> None:
    thresholds = {"dili": {"in": 0.345, "out": 0.203, "n_train": 327.0}}
    assert load_thresholds(save_thresholds(thresholds, tmp_path / "t.json")) == thresholds
