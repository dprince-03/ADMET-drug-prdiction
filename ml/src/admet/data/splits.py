"""Splitting. The TDC split is used exactly as supplied; only validation is carved here.

CLAUDE.md section 2: do not substitute your own split, your own metric, or a different
train/test ratio, however reasonable it seems. This module therefore never touches the test set
-- it partitions ``train_val`` into train and validation by Bemis-Murcko scaffold, seeded.

``test_scaffold_overlap`` exists because the phase 1 gate asserts no InChIKey appears in both
train and test for any of the 22 datasets.
"""

from __future__ import annotations

import pandas as pd


def scaffold_split(
    train_val: pd.DataFrame,
    *,
    val_fraction: float,
    seed: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Carve a scaffold-disjoint validation set out of ``train_val``."""
    raise NotImplementedError


def inchikey_overlap(left: pd.DataFrame, right: pd.DataFrame) -> set[str]:
    """InChIKeys present in both frames. Must be empty for (train, test)."""
    raise NotImplementedError
