"""Cross-validated selection of the stopping epoch.

These tests substitute a fake `train_one`, so they pin the ORCHESTRATION -- how many folds run,
what each is asked for, which run is allowed to touch the test set, and what epoch count the
refit is given. Whether a fold trains correctly is `train_one`'s own business and is covered by
the training tests.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from admet.data.splits import select_epoch
from admet.training import loop as loop_module
from admet.training.loop import TrainResult, train_with_cv_selection


def _result(*, best_epoch: int, test_score: float = float("nan")) -> TrainResult:
    return TrainResult(
        dataset="bioavailability_ma",
        seed=0,
        task="classification",
        metric="roc-auc",
        test_score=test_score,
        val_score=0.7,
        n_train=400,
        n_val=64,
        n_test=128,
        epochs_run=best_epoch + 1,
        best_epoch=best_epoch,
        model="dnn",
        branches="descriptors",
        git_sha="abc1234",
        params=1000,
        gates="{}",
        regime="scratch",
        config="{}",
    )


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Capture every call the orchestrator makes to train_one, and what it returns."""
    calls: list[dict[str, Any]] = []
    # Per-fold best epochs chosen so the median is unambiguous: indices 2, 6, 4 -> counts 3, 7, 5.
    per_fold = [2, 6, 4]

    def fake_train_one(dataset: str, **kwargs: Any) -> TrainResult:
        calls.append({"dataset": dataset, **kwargs})
        fold = kwargs.get("cv_fold")
        if fold is None:
            return _result(best_epoch=0, test_score=0.71)
        return _result(best_epoch=per_fold[fold])

    monkeypatch.setattr(loop_module, "train_one", fake_train_one)
    return calls


def test_every_fold_runs_and_none_touches_the_test_set(recorder: list[dict[str, Any]]) -> None:
    """CLAUDE.md section 5: once per seed per endpoint, whatever K is."""
    train_with_cv_selection("bioavailability_ma", seed=0, cv_folds=3, task="classification")

    folds = [c for c in recorder if c.get("cv_fold") is not None]
    refits = [c for c in recorder if c.get("cv_fold") is None]

    assert len(folds) == 3
    assert len(refits) == 1
    assert [c["cv_fold"] for c in folds] == [0, 1, 2]
    assert all(c["touch_test"] is False for c in folds), "a selection fold scored the test set"
    assert refits[0]["touch_test"] is True


def test_the_refit_gets_the_median_epoch_count_not_the_median_index(
    recorder: list[dict[str, Any]],
) -> None:
    """The off-by-one that would quietly train every refit an epoch short.

    `best_epoch` is the 0-based index parsed out of the checkpoint filename; `max_epochs` is a
    count. Folds stopping at indices 2, 6, 4 chose counts 3, 7, 5, whose median is 5 -- not the
    4 that taking the median of the indices would give.
    """
    train_with_cv_selection("bioavailability_ma", seed=0, cv_folds=3, task="classification")

    refit = next(c for c in recorder if c.get("cv_fold") is None)
    assert refit["max_epochs"] == 5
    assert select_epoch([3, 7, 5]) == 5


def test_the_refit_has_early_stopping_off_by_construction() -> None:
    """Not a mock test: `train_one` must drop EarlyStopping whenever max_epochs is given.

    Re-deciding the stopping epoch on the single noisy validation fold would discard the whole
    point of having cross-validated it.
    """
    source = Path(loop_module.__file__).read_text(encoding="utf-8")
    assert 'if trainer_cfg.get("early_stopping", True) and max_epochs is None:' in source


def test_a_fold_that_reported_no_epoch_is_excluded_not_counted_as_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A checkpointless fold contributes nothing; counting it as 0 would drag the median down."""
    calls: list[dict[str, Any]] = []

    def fake_train_one(dataset: str, **kwargs: Any) -> TrainResult:
        calls.append(kwargs)
        fold = kwargs.get("cv_fold")
        if fold is None:
            return _result(best_epoch=0, test_score=0.71)
        return _result(best_epoch=-1 if fold == 0 else 8)

    monkeypatch.setattr(loop_module, "train_one", fake_train_one)
    train_with_cv_selection("bioavailability_ma", seed=0, cv_folds=3, task="classification")

    refit = next(c for c in calls if c.get("cv_fold") is None)
    # Folds 1 and 2 chose count 9; fold 0 is excluded. Median of [9, 9] is 9, not 6.
    assert refit["max_epochs"] == 9


def test_every_fold_failing_raises_rather_than_defaulting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_train_one(dataset: str, **kwargs: Any) -> TrainResult:
        return _result(best_epoch=-1)

    monkeypatch.setattr(loop_module, "train_one", fake_train_one)
    with pytest.raises(ValueError, match="every fold must report one"):
        train_with_cv_selection("bioavailability_ma", seed=0, cv_folds=3, task="classification")


@pytest.mark.parametrize("folds", [0, 1, -2])
def test_fewer_than_two_folds_is_refused(folds: int) -> None:
    with pytest.raises(ValueError, match="at least 2 folds"):
        train_with_cv_selection("bioavailability_ma", seed=0, cv_folds=folds)


def test_only_the_refit_carries_a_test_score(recorder: list[dict[str, Any]]) -> None:
    """The returned result is the refit's, and it is the one with a number in it."""
    result = train_with_cv_selection(
        "bioavailability_ma", seed=0, cv_folds=3, task="classification"
    )
    assert result.test_score == pytest.approx(0.71)


def test_the_datamodule_passes_the_cv_coordinates_through(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without this the module would silently read seed{N} and the folds would be decorative."""
    from admet.data import datamodule as dm_module

    seen: list[dict[str, Any]] = []

    def fake_load_fold(dataset: str, **kwargs: Any) -> Any:
        seen.append(kwargs)
        raise RuntimeError("stop here; the arguments are what is under test")

    monkeypatch.setattr(dm_module, "load_fold", fake_load_fold)
    module = dm_module.AdmetDataModule(
        "bioavailability_ma",
        featurised_dir=Path("x"),
        processed_dir=Path("y"),
        seed=3,
        cv_folds=5,
        cv_fold=2,
    )
    with pytest.raises(RuntimeError):
        module.setup()

    assert seen[0]["cv_folds"] == 5
    assert seen[0]["cv_fold"] == 2
    assert seen[0]["seed"] == 3


def test_a_folds_artefacts_are_named_so_they_cannot_be_mistaken_for_a_scored_run() -> None:
    """Checkpoint, run id and predictions all carry the fold.

    Verified empirically on 2026-12-26: without the suffix a 3-fold run wrote
    `...epoch=002.ckpt` and `...epoch=002-v1.ckpt` for a fold and the refit, telling them apart
    by write order alone. Asserted against the source because the mock-based tests above never
    construct a ModelCheckpoint.
    """
    source = Path(loop_module.__file__).read_text(encoding="utf-8")
    assert 'suffix = "" if cv_fold is None else f"-cv{cv_folds}f{cv_fold}"' in source
    # The pattern moved into a kwargs dict on 2026-12-27, when checkpointing gained the
    # warmup-hold guard; the filename itself is unchanged, so this asserts the pattern rather
    # than the line that carried it.
    assert '"filename": f"{dataset}-seed{seed}{suffix}-{{epoch:03d}}"' in source
    assert 'run_id = f"{dataset}-{model_name}-{regime}-seed{seed}{suffix}-' in source
