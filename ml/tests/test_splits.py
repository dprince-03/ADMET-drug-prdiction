"""Scaffold leaking between train and test.

Phase 1 gate: no InChIKey appears in both train and test for any of the 22 datasets. The TDC
split is used exactly as supplied, so a violation here means the pipeline corrupted it, not that
the benchmark is wrong.
"""

from __future__ import annotations


def test_no_inchikey_in_both_train_and_test() -> None:
    """Checked for all 22 datasets. The gate condition, as a test."""
    raise NotImplementedError


def test_validation_split_is_scaffold_disjoint() -> None:
    """No Bemis-Murcko scaffold spans the train/validation boundary."""
    raise NotImplementedError


def test_tdc_split_is_not_resplit() -> None:
    """Row counts must match what the benchmark group supplied, exactly."""
    raise NotImplementedError
