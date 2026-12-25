"""The XGBoost control, and the guarantee that tuning never sees the test fold.

Phase 2 is the phase not to skip: if the control cannot roughly reproduce what the literature
reports for its own model class, the fault is in the data pipeline and every neural number
afterwards is wrong in the same way (07-PROJECT-PLAN).
"""

from __future__ import annotations

import ast
import inspect
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from admet.baselines import xgb as baseline
from admet.baselines.xgb import BaselineResult, result_to_row, summarise, write_results

ROOT = Path(__file__).resolve().parents[2]
FEATURISED = ROOT / "data" / "featurised"
PROCESSED = ROOT / "data" / "processed"

needs_prepared = pytest.mark.skipif(
    not (FEATURISED / "caco2_wang" / "seed0").is_dir(),
    reason="run `admet data prepare` first; the featurised layer is gitignored",
)


def test_tune_never_receives_the_test_fold() -> None:
    """Structural check on CLAUDE.md section 5.

    ``tune`` is handed train and validation arrays explicitly and has no parameter through which a
    test fold could arrive. Asserting on the signature means the guarantee survives someone
    "helpfully" adding an early-stopping set later.
    """
    parameters = set(inspect.signature(baseline.tune).parameters)
    assert "x_val" in parameters and "y_val" in parameters
    forbidden = {name for name in parameters if "test" in name.lower()}
    assert not forbidden, f"tune() can see the test fold through {forbidden}"


def test_tune_body_does_not_load_a_test_fold() -> None:
    """And it must not fetch one for itself."""
    source = inspect.getsource(baseline.tune)
    tree = ast.parse(source.lstrip())
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert node.value != "test", "tune() references the test split by name"
    assert "load_fold" not in source, "tune() loads folds itself rather than being handed arrays"


def test_classification_predicts_probabilities() -> None:
    """roc-auc and pr-auc are computed on the positive-class probability, not a hard label."""
    source = inspect.getsource(baseline._predict)
    assert "predict_proba" in source


def test_results_round_trip(tmp_path: Path) -> None:
    rows = [
        result_to_row(
            BaselineResult(
                dataset="caco2_wang",
                seed=seed,
                task="regression",
                metric="mae",
                test_score=0.30 + seed / 100,
                val_score=0.40,
                n_train=600,
                n_val=90,
                n_test=180,
                n_features=2247,
                best_iteration=0,
                tuned=False,
                params="{}",
            )
        )
        for seed in range(5)
    ]
    path = tmp_path / "baseline.parquet"
    write_results(rows, path)

    frame = pd.read_parquet(path)
    assert len(frame) == 5
    assert set(frame["seed"]) == {0, 1, 2, 3, 4}

    summary = summarise(path)
    assert len(summary) == 1
    assert summary.iloc[0]["seeds"] == 5
    assert summary.iloc[0]["mean"] == pytest.approx(np.mean([0.30 + s / 100 for s in range(5)]))


def test_rerunning_a_seed_replaces_rather_than_duplicates(tmp_path: Path) -> None:
    """The results file must not hold two different answers to the same question."""
    path = tmp_path / "baseline.parquet"
    base = BaselineResult(
        dataset="dili",
        seed=0,
        task="binary",
        metric="roc-auc",
        test_score=0.70,
        val_score=0.68,
        n_train=300,
        n_val=40,
        n_test=96,
        n_features=2247,
        best_iteration=0,
        tuned=False,
        params="{}",
    )
    write_results([result_to_row(base)], path)
    improved = BaselineResult(**{**base.__dict__, "test_score": 0.80})
    write_results([result_to_row(improved)], path)

    frame = pd.read_parquet(path)
    assert len(frame) == 1
    assert frame.iloc[0]["test_score"] == pytest.approx(0.80)


@needs_prepared
def test_features_combine_fingerprint_and_descriptors() -> None:
    """2048 ECFP4 bits plus however many descriptor columns survived selection."""
    from admet.data.prepare import load_fold

    fold = load_fold(
        "caco2_wang", split="train", featurised_dir=FEATURISED, processed_dir=PROCESSED, seed=0
    )
    features = baseline._features(fold)
    assert features.shape[0] == len(fold)
    assert features.shape[1] == 2048 + fold.descriptors.shape[1]
    assert np.isfinite(features).all()


@pytest.mark.slow
@needs_prepared
def test_untuned_baseline_beats_predicting_the_mean() -> None:
    """A control that cannot beat the mean would say the features carry no signal at all.

    Deliberately a weak bar. The point of phase 2 is not that the tree is good, it is that the
    pipeline feeding it is not broken.
    """
    from admet.data.prepare import load_fold
    from admet.eval.metrics import score

    result = baseline.train_baseline(
        "caco2_wang",
        seed=0,
        task="regression",
        metric="mae",
        featurised_dir=FEATURISED,
        processed_dir=PROCESSED,
        n_trials=0,
    )
    train = load_fold(
        "caco2_wang", split="train", featurised_dir=FEATURISED, processed_dir=PROCESSED, seed=0
    )
    test = load_fold(
        "caco2_wang", split="test", featurised_dir=FEATURISED, processed_dir=PROCESSED, seed=0
    )
    mean_only = score(test.y, np.full_like(test.y, float(np.mean(train.y))), metric="mae")
    assert result.test_score < mean_only, (
        f"XGBoost MAE {result.test_score:.4f} is no better than predicting the training mean "
        f"({mean_only:.4f}); the features or the labels are not connected"
    )


def test_early_stopping_fit_cannot_see_the_test_fold() -> None:
    """Early stopping reads validation. CLAUDE.md section 5 allows exactly that, and nothing more."""
    parameters = set(inspect.signature(baseline._fit_with_early_stopping).parameters)
    assert {"x_val", "y_val"} <= parameters
    assert not {name for name in parameters if "test" in name.lower()}


def test_every_metric_has_an_early_stopping_criterion() -> None:
    """Stopping on a different quantity from the reported one selects the wrong model."""
    from admet.eval.metrics import METRICS

    assert set(baseline._EVAL_METRIC) == set(METRICS), (
        "a metric exists with no XGBoost early-stopping equivalent; it would KeyError at fit time"
    )


def test_tree_count_is_not_in_the_search_space() -> None:
    """It is decided by early stopping, so searching it too would be budget spent twice."""

    class _Trial:
        """Records which parameters the space asks for, without running Optuna."""

        def __init__(self) -> None:
            self.asked: list[str] = []

        def suggest_int(self, name: str, low: int, high: int, **_: object) -> int:
            self.asked.append(name)
            return low

        def suggest_float(self, name: str, low: float, high: float, **_: object) -> float:
            self.asked.append(name)
            return low

    trial = _Trial()
    space = baseline.search_space(trial)
    assert "n_estimators" not in space, (
        "n_estimators is back in the search space; it is set by early stopping instead"
    )
    assert "n_estimators" not in trial.asked
    # And the parameters that are searched are still there.
    assert {"max_depth", "learning_rate", "subsample", "colsample_bytree"} <= set(space)


@pytest.mark.parametrize("task", ["binary", "regression"])
def test_caller_params_override_model_defaults(task: str) -> None:
    """Regression guard: `_make_model` hardcodes an eval_metric, and the early-stopping path
    passes its own. Merging defaults-then-params keeps that from raising
    `got multiple values for keyword argument 'eval_metric'` on the first classification endpoint.
    """
    model = baseline._make_model(task, {"eval_metric": "auc", "n_estimators": 7})
    assert model.get_params()["eval_metric"] == "auc"
    assert model.get_params()["n_estimators"] == 7


def test_xgboost_leaves_cores_free() -> None:
    """A sweep is a background job and must not take the whole machine.

    `n_jobs: -1` measured at 1440% CPU of 16 cores, driving load average to 21.5 while the user's
    own containers and VM were running.
    """
    import os

    assert baseline.BASE_PARAMS["n_jobs"] != -1, "n_jobs=-1 takes every core"
    assert baseline.BASE_PARAMS["n_jobs"] >= 1
    cores = os.cpu_count() or 2
    if cores > baseline.RESERVED_CORES:
        assert baseline.BASE_PARAMS["n_jobs"] <= cores - baseline.RESERVED_CORES
