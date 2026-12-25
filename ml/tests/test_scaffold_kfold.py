"""Cross-validated model selection for small, imbalanced endpoints.

Added 2026-12-26 as general hygiene, NOT as a diagnosis. The 64-molecule validation fold on
`bioavailability_ma` was once written up as the leading explanation for a reproduction failure;
that failure turned out not to exist (the reference value was another benchmark's). The fold is
still a weak selection signal on a 511-row endpoint at 77% positive, so the fix stands on its own
merits -- it is just not evidence of anything.
"""

from __future__ import annotations

import pandas as pd
import pytest

from admet.data.splits import scaffold_kfold, select_epoch


def _frame(groups: dict[str, int]) -> pd.DataFrame:
    rows = [
        {"smiles": f"{scaffold}-{i}", "scaffold": scaffold, "y": i % 2}
        for scaffold, count in groups.items()
        for i in range(count)
    ]
    return pd.DataFrame(rows)


def test_folds_cover_every_row_exactly_once() -> None:
    frame = _frame({f"s{i}": (i % 4) + 1 for i in range(20)})
    partition = scaffold_kfold(frame, folds=5, seed=0)

    assert len(partition) == 5
    seen = pd.concat([validation for _, validation in partition])
    assert len(seen) == len(frame), "the validation folds must partition train_val"
    assert set(seen["smiles"]) == set(frame["smiles"])


def test_no_scaffold_crosses_a_fold_boundary() -> None:
    """The point of a scaffold split: validation measures unseen chemistry, not unseen rows."""
    frame = _frame({f"s{i}": 3 for i in range(12)})
    for train, validation in scaffold_kfold(frame, folds=4, seed=1):
        assert not set(train["scaffold"]) & set(validation["scaffold"])


def test_folds_are_close_in_size_despite_uneven_groups() -> None:
    """One dominant scaffold must not leave a fold several times the size of another."""
    frame = _frame({"big": 40, **{f"s{i}": 2 for i in range(30)}})
    sizes = [len(validation) for _, validation in scaffold_kfold(frame, folds=5, seed=2)]
    assert max(sizes) <= 4 * min(sizes), f"folds badly unbalanced: {sizes}"


def test_the_partition_depends_on_the_seed() -> None:
    """Otherwise the five-seed spread reports weight initialisation alone."""
    frame = _frame({f"s{i}": (i % 3) + 1 for i in range(24)})
    first = [set(v["smiles"]) for _, v in scaffold_kfold(frame, folds=4, seed=0)]
    second = [set(v["smiles"]) for _, v in scaffold_kfold(frame, folds=4, seed=1)]
    assert first != second


def test_too_few_scaffolds_raises_rather_than_silently_reducing_folds() -> None:
    frame = _frame({"a": 10, "b": 10})
    with pytest.raises(ValueError, match="too little distinct chemistry"):
        scaffold_kfold(frame, folds=5, seed=0)


def test_fewer_than_two_folds_raises() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        scaffold_kfold(_frame({"a": 5, "b": 5}), folds=1, seed=0)


def test_a_frame_without_scaffolds_raises() -> None:
    frame = pd.DataFrame({"smiles": ["C", "CC"], "y": [0, 1]})
    with pytest.raises(ValueError, match="scaffold"):
        scaffold_kfold(frame, folds=2, seed=0)


@pytest.mark.parametrize(
    ("selected", "expected"),
    [
        ([1, 6, 7, 13, 14], 7),  # the five seeds actually observed on bioavailability_ma
        ([5, 5, 5], 5),
        ([1, 14], 8),  # even count, ties round up
        ([3], 3),
    ],
)
def test_select_epoch_takes_the_median(selected: list[int], expected: int) -> None:
    assert select_epoch(selected) == expected


def test_select_epoch_resists_a_single_outlier() -> None:
    """A mean would be dragged by the fold that stopped at epoch 1; a median is not."""
    assert select_epoch([1, 10, 11, 12, 13]) == 11
    assert select_epoch([1, 10, 11, 12, 13]) != round(sum([1, 10, 11, 12, 13]) / 5)


def test_select_epoch_refuses_an_empty_selection() -> None:
    """An empty selection means every fold failed; a silent default would hide that."""
    with pytest.raises(ValueError, match="no per-fold epochs"):
        select_epoch([])


def test_fold_dir_name_separates_cv_folds_from_the_reported_fold() -> None:
    """A CV fold's scaler is fitted on less data, so it must not be loadable as the real fold."""
    from admet.data.prepare import fold_dir_name

    assert fold_dir_name(seed=3) == "seed3"
    assert fold_dir_name(seed=3, cv_folds=5, cv_fold=0) == "seed3/cv5_fold0"
    assert fold_dir_name(seed=0, cv_folds=5, cv_fold=4) == "seed0/cv5_fold4"


def test_fold_dir_name_refuses_half_specified_cv() -> None:
    from admet.data.prepare import fold_dir_name

    with pytest.raises(ValueError, match="must be given together"):
        fold_dir_name(seed=0, cv_folds=5)
    with pytest.raises(ValueError, match="must be given together"):
        fold_dir_name(seed=0, cv_fold=2)
