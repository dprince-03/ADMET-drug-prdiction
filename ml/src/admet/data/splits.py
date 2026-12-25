"""Splitting. The TDC split is used exactly as supplied; only validation is carved here.

CLAUDE.md section 2: do not substitute your own split, your own metric, or a different
train/test ratio, however reasonable it seems. This module therefore never touches the test set
-- it partitions ``train_val`` into train and validation by Bemis-Murcko scaffold, seeded.

``test_scaffold_overlap`` exists because the phase 1 gate asserts no InChIKey appears in both
train and test for any of the 22 datasets.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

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


def scaffold_kfold(
    train_val: pd.DataFrame,
    *,
    folds: int,
    seed: int,
) -> list[tuple[pd.DataFrame, pd.DataFrame]]:
    """Scaffold-disjoint K-fold partition of ``train_val``, for model selection only.

    **Why this exists.** A single validation carve is a weak selection signal on a small,
    imbalanced endpoint. On ``bioavailability_ma`` (511 train_val rows, 77% positive) it leaves 64
    validation molecules of which roughly fifteen are negative; across five seeds the validation
    AUROC ranged 0.589 to 0.862 and the selected epoch ranged 1 to 14. Early stopping was being
    driven by noise. Averaging the selection signal over K folds costs K times the training and
    removes most of that variance.

    **What this is not for.** It selects an epoch or a hyperparameter; it does not produce a
    reported score, and the K fold models are not ensembled into one. Ensembling would change the
    model class and make the result incomparable with every single-model number in the project.
    The protocol stays: select here, refit once on all of ``train_val``, touch the test set once
    (CLAUDE.md sections 2 and 5).

    Scaffold groups are assigned to folds largest-first into whichever fold is currently smallest,
    which keeps the folds close in size despite very uneven group sizes. The *assignment order* is
    seeded, so different seeds give different partitions and the five-seed spread still reflects
    the data partition and not only weight initialisation.

    Args:
        train_val: the training pool, carrying a ``scaffold`` column.
        folds: how many folds. Must be at least 2 and at most the number of scaffold groups.
        seed: shuffles the group order before assignment.

    Returns:
        ``folds`` pairs of ``(train, validation)``, each validation fold disjoint from its train
        side by scaffold, and the validation folds collectively covering every row exactly once.

    Raises:
        ValueError: if ``folds`` is out of range, the frame is empty, lacks ``scaffold``, or the
            partition leaves a fold empty.
    """
    if folds < 2:
        raise ValueError(f"folds must be at least 2, got {folds}")
    if "scaffold" not in train_val.columns:
        raise ValueError("train_val must carry a `scaffold` column; run clean_dataset first")
    if train_val.empty:
        raise ValueError("cannot split an empty frame")

    groups = [frame for _, frame in train_val.groupby("scaffold", sort=True)]
    if folds > len(groups):
        raise ValueError(
            f"cannot make {folds} scaffold-disjoint folds from {len(groups)} scaffold group(s); "
            "this endpoint has too little distinct chemistry for cross-validated selection"
        )

    order = pd.Series(range(len(groups))).sample(frac=1.0, random_state=seed).tolist()
    # Largest group first, so one dominant scaffold cannot land last and unbalance a fold it is
    # then too late to compensate for. The seeded shuffle above breaks ties between equal sizes.
    order.sort(key=lambda position: -len(groups[position]))

    buckets: list[list[int]] = [[] for _ in range(folds)]
    sizes = [0] * folds
    for position in order:
        target = sizes.index(min(sizes))
        buckets[target].extend(groups[position].index.tolist())
        sizes[target] += len(groups[position])

    partition: list[tuple[pd.DataFrame, pd.DataFrame]] = []
    for index, held_out in enumerate(buckets):
        if not held_out:
            raise ValueError(
                f"fold {index} came out empty from {len(groups)} scaffold group(s); "
                f"reduce folds below {folds}"
            )
        validation = train_val.loc[held_out]
        train = train_val.drop(index=held_out)
        if train.empty:
            raise ValueError(f"fold {index} left no training rows")

        leaked = set(train["scaffold"]) & set(validation["scaffold"])
        if leaked:
            raise ValueError(f"fold {index} leaked {len(leaked)} scaffold(s) across train/val")

        partition.append((train.reset_index(drop=True), validation.reset_index(drop=True)))

    logger.debug(
        "scaffold %d-fold seed=%d: validation sizes %s",
        folds,
        seed,
        [len(v) for _, v in partition],
    )
    return partition


def select_epoch(selected: Sequence[int]) -> int:
    """One stopping epoch from the per-fold choices.

    The **median**, not the mean: the per-fold choice is an ordinal position in a noisy sequence,
    and on a small endpoint one fold routinely stops at epoch 1 while another runs to 14. A mean
    is dragged by that single outlier; a median is not. Ties round up, because stopping too early
    on a small endpoint costs more than one extra epoch of overfitting.

    Raises:
        ValueError: if no epochs were supplied -- an empty selection means every fold failed, and
            silently returning a default would hide that.
    """
    if not selected:
        raise ValueError("no per-fold epochs to select from; every fold must report one")
    ordered = sorted(selected)
    middle = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return int(ordered[middle])
    return int(-(-(ordered[middle - 1] + ordered[middle]) // 2))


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


def tdc_train_valid_split(
    cleaned_train_val: pd.DataFrame,
    *,
    dataset: str,
    seed: int,
    raw_dir: Path,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Partition ``train_val`` using TDC's own per-seed split, as supplied.

    This replaces :func:`scaffold_split` for anything that will be compared with the leaderboard.
    TDC's ``get_train_valid_split`` targets a 0.125 hold-out, not the 0.1 this project's config
    originally asked for, and applies the split method the benchmark declares for itself. The
    realised fraction varies -- scaffold splitting assigns whole groups, so caco2_wang lands on
    0.125 while solubility_aqsoldb lands on 0.220. That is TDC's unevenness and it is reproduced,
    not corrected. Using
    our own carve-out instead is exactly the substitution CLAUDE.md section 2 forbids "however
    reasonable it seems" -- published numbers were produced against TDC's partition, and early
    stopping and model selection both read the validation side.

    Rows removed during cleaning simply do not appear. Every surviving row's ``smiles_raw`` is a
    row TDC supplied, so each resolves to one side or the other; the function asserts this rather
    than silently dropping an unresolved row into train.
    """
    if "smiles_raw" not in cleaned_train_val.columns:
        raise ValueError("cleaned frame must carry `smiles_raw` to map onto TDC's split")

    from tdc.benchmark_group import admet_group

    group = admet_group(path=str(raw_dir))
    tdc_train, tdc_valid = group.get_train_valid_split(seed=seed, benchmark=dataset)

    valid_smiles = set(tdc_valid["Drug"])
    train_smiles = set(tdc_train["Drug"])

    unresolved = set(cleaned_train_val["smiles_raw"]) - (valid_smiles | train_smiles)
    if unresolved:
        raise ValueError(
            f"{dataset} seed {seed}: {len(unresolved)} cleaned row(s) are in neither side of "
            f"TDC's split, e.g. {sorted(unresolved)[:3]}. The cleaned frame and the raw CSV have "
            f"diverged."
        )

    is_valid = cleaned_train_val["smiles_raw"].isin(valid_smiles)
    validation = cleaned_train_val.loc[is_valid]
    train = cleaned_train_val.loc[~is_valid]

    if train.empty or validation.empty:
        raise ValueError(
            f"{dataset} seed {seed}: TDC's split produced an empty side "
            f"(train={len(train)}, val={len(validation)})"
        )

    logger.info(
        "%s seed %d: TDC split -> train=%d val=%d (%.1f%% validation)",
        dataset,
        seed,
        len(train),
        len(validation),
        100 * len(validation) / len(cleaned_train_val),
    )
    return train.reset_index(drop=True), validation.reset_index(drop=True)
