"""Splitting. The TDC split is used exactly as supplied; only validation is carved here.

CLAUDE.md section 2: do not substitute your own split, your own metric, or a different
train/test ratio, however reasonable it seems. This module therefore never touches the test set
-- it partitions ``train_val`` into train and validation by Bemis-Murcko scaffold, seeded.

``test_scaffold_overlap`` exists because the phase 1 gate asserts no InChIKey appears in both
train and test for any of the 22 datasets.
"""

from __future__ import annotations

import logging

import pandas as pd

logger = logging.getLogger(__name__)


def scaffold_split(
    train_val: pd.DataFrame,
    *,
    val_fraction: float,
    seed: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Carve a scaffold-disjoint validation set out of ``train_val``.

    Scaffold groups are shuffled with the seed, then filled into validation until it reaches
    ``val_fraction``. A whole scaffold group always lands in one split, which is what makes the
    validation set measure generalisation to unseen chemistry rather than to unseen rows of the
    same chemical series.

    Groups are shuffled rather than sorted by size. The common "largest groups to train" ordering
    is deterministic without a seed, so every seed would produce the identical split and the
    five-seed protocol would report the variance of weight initialisation alone, not of the data
    partition -- understating the spread the write-up reports.
    """
    if not 0.0 < val_fraction < 1.0:
        raise ValueError(f"val_fraction must lie in (0, 1), got {val_fraction}")
    if "scaffold" not in train_val.columns:
        raise ValueError("train_val must carry a `scaffold` column; run clean_dataset first")
    if train_val.empty:
        raise ValueError("cannot split an empty frame")

    groups = [frame for _, frame in train_val.groupby("scaffold", sort=True)]
    order = pd.Series(range(len(groups))).sample(frac=1.0, random_state=seed).tolist()

    target = round(len(train_val) * val_fraction)
    val_indices: list[int] = []
    taken = 0

    for position in order:
        group = groups[position]
        # Stop before overshooting: a single large scaffold group can otherwise push validation
        # far past the requested fraction, shrinking train and changing the protocol.
        if taken >= target:
            break
        if taken > 0 and taken + len(group) > target * 1.5:
            continue
        val_indices.extend(group.index.tolist())
        taken += len(group)

    validation = train_val.loc[val_indices]
    train = train_val.drop(index=val_indices)

    if train.empty or validation.empty:
        raise ValueError(
            f"scaffold split produced an empty side (train={len(train)}, val={len(validation)}); "
            f"the endpoint may have too few scaffolds for val_fraction={val_fraction}"
        )

    leaked = set(train["scaffold"]) & set(validation["scaffold"])
    if leaked:
        raise ValueError(f"scaffold split leaked {len(leaked)} scaffold(s) across train/val")

    logger.debug(
        "scaffold split seed=%d: train=%d val=%d (%.1f%% requested %.1f%%)",
        seed,
        len(train),
        len(validation),
        100 * len(validation) / len(train_val),
        100 * val_fraction,
    )
    return train.reset_index(drop=True), validation.reset_index(drop=True)


def inchikey_overlap(left: pd.DataFrame, right: pd.DataFrame) -> set[str]:
    """InChIKeys present in both frames. Must be empty for (train, test)."""
    if "inchikey" not in left.columns or "inchikey" not in right.columns:
        raise ValueError("both frames must carry an `inchikey` column")
    return set(left["inchikey"]) & set(right["inchikey"])


def scaffold_overlap(left: pd.DataFrame, right: pd.DataFrame) -> set[str]:
    """Bemis-Murcko scaffolds present in both frames.

    Unlike :func:`inchikey_overlap` this is NOT required to be empty for (train_val, test): TDC's
    own scaffold split assigns whole scaffold groups to one side, but the benchmark group is
    supplied as-is and is not re-derived here. It is reported, not asserted, so a surprising
    overlap is visible without the pipeline claiming the official split is wrong.
    """
    if "scaffold" not in left.columns or "scaffold" not in right.columns:
        raise ValueError("both frames must carry a `scaffold` column")
    return set(left["scaffold"]) & set(right["scaffold"])
