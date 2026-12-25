"""XGBoost on ECFP4 + RDKit descriptors. The number every neural result is judged against.

On the TDC leaderboard a tuned gradient-boosted tree ranks first on roughly half the 22 tasks.
Expect it to win often, and report it when it does (CLAUDE.md section 4).

Phase 2 is the phase not to skip: if this control cannot reproduce roughly what the literature
reports for its own model class, the fault is in the data pipeline and every neural number
produced afterwards will be wrong in the same way (07-PROJECT-PLAN).
"""

from __future__ import annotations

import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd
import xgboost as xgb

from admet.data.prepare import load_fold
from admet.eval.metrics import direction, score
from admet.tasks import is_classification

logger = logging.getLogger(__name__)

#: Fixed across every endpoint so the control is one model class, not twenty-two. Only the search
#: space below varies per run, and only against validation.
#: Cores left free for the rest of the machine. `n_jobs: -1` takes all of them, which on a
#: developer workstation means the sweep competes with the editor, containers and VMs: measured at
#: 1440% CPU of 16 cores, driving load average to 21.5 while a k8s cluster and a QEMU VM were also
#: running. A sweep is a background job and should behave like one.
#:
#: Overridable with ADMET_XGB_THREADS for a dedicated machine, where leaving cores idle is waste.
RESERVED_CORES = 4


def _default_threads() -> int:
    """Cores for XGBoost: all but `RESERVED_CORES`, at least 1."""
    override = os.environ.get("ADMET_XGB_THREADS")
    if override:
        return max(1, int(override))
    return max(1, (os.cpu_count() or 2) - RESERVED_CORES)


BASE_PARAMS: dict[str, Any] = {
    "tree_method": "hist",
    "n_jobs": _default_threads(),
    "verbosity": 0,
}


@dataclass(frozen=True)
class BaselineResult:
    """One endpoint at one seed. Written to ``results/baseline.parquet``."""

    dataset: str
    seed: int
    task: str
    metric: str
    test_score: float
    val_score: float
    n_train: int
    n_val: int
    n_test: int
    n_features: int
    best_iteration: int
    tuned: bool
    params: str


def _features(fold: Any) -> npt.NDArray[np.float32]:
    """ECFP4 bits and scaled descriptors, side by side.

    The fingerprint is flattened back out of its 32x64 CNN arrangement: a tree has no notion of
    spatial locality, so the grid means nothing to it.
    """
    bits = fold.fingerprints.reshape(len(fold), -1).astype(np.float32)
    return np.hstack([bits, fold.descriptors.astype(np.float32)])


def _make_model(task: str, params: dict[str, Any]) -> xgb.XGBModel:
    """A classifier or a regressor, chosen from the endpoint's declared task."""
    # Defaults first, caller's params second, so an explicit `eval_metric` from the early-stopping
    # path overrides the default instead of colliding with it as a duplicate keyword.
    if is_classification(task):
        defaults: dict[str, Any] = {"objective": "binary:logistic", "eval_metric": "logloss"}
        return xgb.XGBClassifier(**BASE_PARAMS, **{**defaults, **params})
    return xgb.XGBRegressor(**BASE_PARAMS, **{**{"objective": "reg:squarederror"}, **params})


def _predict(model: xgb.XGBModel, features: npt.NDArray[np.float32], task: str) -> Any:
    """Probabilities for a classifier, values for a regressor.

    Both TDC classification metrics -- roc-auc and pr-auc -- are computed on the positive-class
    probability. Handing them a hard 0/1 label would silently discard the ranking information both
    metrics exist to measure, and would score a good model as a mediocre one.
    """
    if is_classification(task):
        return model.predict_proba(features)[:, 1]
    return model.predict(features)


def search_space(trial: Any) -> dict[str, Any]:
    """The Optuna search space. Modest by design: this is a control, not a contender.

    Ranges follow the usual small-data gradient-boosting envelope -- shallow trees, strong
    regularisation, heavy subsampling -- because fifteen of the twenty-two endpoints have fewer
    than 2,000 compounds and a deep unregularised forest simply memorises them.

    The number of trees is deliberately NOT searched. It is decided by early stopping against the
    validation fold, which is both cheaper and better: sampling `n_estimators` from a grid spends
    most of its budget fitting 1,200-tree forests that stopped improving at 200, and it lets a trial
    win on tree count rather than on the parameters actually being tuned.
    """
    return {
        "max_depth": trial.suggest_int("max_depth", 2, 10),
        "learning_rate": trial.suggest_float("learning_rate", 0.005, 0.3, log=True),
        "subsample": trial.suggest_float("subsample", 0.5, 1.0),
        "colsample_bytree": trial.suggest_float("colsample_bytree", 0.3, 1.0),
        "min_child_weight": trial.suggest_float("min_child_weight", 1e-2, 20.0, log=True),
        "reg_lambda": trial.suggest_float("reg_lambda", 1e-3, 50.0, log=True),
        "reg_alpha": trial.suggest_float("reg_alpha", 1e-4, 10.0, log=True),
    }


#: Upper bound on boosting rounds. Never reached in practice -- early stopping against validation
#: decides the real count, and `best_iteration` records it.
MAX_ROUNDS = 3000

#: Rounds without validation improvement before stopping.
EARLY_STOPPING_ROUNDS = 50

#: XGBoost's name for each metric, for the early-stopping criterion. Stopping on a different
#: quantity from the one being reported would select the wrong model: a classifier stopped on
#: logloss is not the classifier that maximises AUPRC.
_EVAL_METRIC = {
    "mae": "mae",
    "rmse": "rmse",
    "spearman": "rmse",  # XGBoost has no rank-correlation objective; RMSE is the usable proxy.
    "roc-auc": "auc",
    "pr-auc": "aucpr",
}


def _fit_with_early_stopping(
    task: str,
    params: dict[str, Any],
    x_train: npt.NDArray[np.float32],
    y_train: npt.NDArray[np.float64],
    x_val: npt.NDArray[np.float32],
    y_val: npt.NDArray[np.float64],
    *,
    metric: str,
) -> xgb.XGBModel:
    """Fit, letting the VALIDATION fold decide how many trees to keep.

    The validation fold is the right place for this -- it is what early stopping, model selection
    and tuning are all allowed to read (CLAUDE.md section 5). The test fold is not passed in.
    """
    model = _make_model(
        task,
        {
            **params,
            "n_estimators": MAX_ROUNDS,
            "early_stopping_rounds": EARLY_STOPPING_ROUNDS,
            "eval_metric": _EVAL_METRIC[metric],
        },
    )
    model.fit(x_train, y_train, eval_set=[(x_val, y_val)], verbose=False)
    return model


def tune(
    dataset: str,
    *,
    task: str,
    metric: str,
    x_train: npt.NDArray[np.float32],
    y_train: npt.NDArray[np.float64],
    x_val: npt.NDArray[np.float32],
    y_val: npt.NDArray[np.float64],
    n_trials: int,
    seed: int,
) -> dict[str, Any]:
    """Search hyperparameters against VALIDATION ONLY.

    The test fold is not touched here and is not passed in. That is the whole point: tuning that
    can see test produces a number that cannot be compared with anything (CLAUDE.md section 5).
    """
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)

    def objective(trial: Any) -> float:
        params = search_space(trial)
        model = _fit_with_early_stopping(
            task, {**params, "random_state": seed}, x_train, y_train, x_val, y_val, metric=metric
        )
        return score(y_val, _predict(model, x_val, task), metric=metric)

    study = optuna.create_study(
        direction="minimize" if direction(metric) == "minimise" else "maximize",
        sampler=optuna.samplers.TPESampler(seed=seed),
        study_name=f"{dataset}-seed{seed}",
    )
    study.optimize(objective, n_trials=n_trials, show_progress_bar=False)

    logger.info(
        "%s seed %d: best validation %s=%.4f after %d trials",
        dataset,
        seed,
        metric,
        study.best_value,
        n_trials,
    )
    return dict(study.best_params)


def train_baseline(
    dataset: str,
    *,
    seed: int,
    params: dict[str, Any] | None = None,
    task: str = "regression",
    metric: str = "mae",
    featurised_dir: Path,
    processed_dir: Path,
    n_trials: int = 0,
) -> BaselineResult:
    """Train and evaluate one endpoint at one seed. Tuned against validation only.

    With ``n_trials > 0`` the hyperparameters are searched against validation and the winner is
    refitted on train before the test fold is read. The test fold is read exactly once, at the
    end, after every choice has already been made.
    """
    folds = {
        name: load_fold(
            dataset,
            split=name,
            featurised_dir=featurised_dir,
            processed_dir=processed_dir,
            seed=seed,
        )
        for name in ("train", "val", "test")
    }
    x = {name: _features(fold) for name, fold in folds.items()}
    y = {name: fold.y for name, fold in folds.items()}

    tuned = n_trials > 0
    if tuned:
        chosen = tune(
            dataset,
            task=task,
            metric=metric,
            x_train=x["train"],
            y_train=y["train"],
            x_val=x["val"],
            y_val=y["val"],
            n_trials=n_trials,
            seed=seed,
        )
    else:
        chosen = dict(params or {})

    model = _fit_with_early_stopping(
        task,
        {**chosen, "random_state": seed},
        x["train"],
        y["train"],
        x["val"],
        y["val"],
        metric=metric,
    )

    # Reported for the record, but note it is not a held-out number for the chosen configuration:
    # validation selected both the hyperparameters and the tree count, so it is optimistic. The
    # test score below is the one that means anything.
    val_score = score(y["val"], _predict(model, x["val"], task), metric=metric)
    # The test fold is touched here, once, and nothing after this line changes the model.
    test_score = score(y["test"], _predict(model, x["test"], task), metric=metric)

    return BaselineResult(
        dataset=dataset,
        seed=seed,
        task=task,
        metric=metric,
        test_score=test_score,
        val_score=val_score,
        n_train=len(folds["train"]),
        n_val=len(folds["val"]),
        n_test=len(folds["test"]),
        n_features=int(x["train"].shape[1]),
        best_iteration=int(getattr(model, "best_iteration", 0) or 0),
        tuned=tuned,
        params=repr(dict(sorted(chosen.items()))),
    )


def write_results(rows: list[dict[str, Any]], path: Path) -> None:
    """Append to ``results/baseline.parquet``; committed per R-5."""
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    if path.is_file():
        frame = pd.concat([pd.read_parquet(path), frame], ignore_index=True)
        # A rerun of the same (dataset, seed) replaces its row rather than adding a second one,
        # so the file cannot accumulate two different answers to the same question.
        frame = frame.drop_duplicates(subset=["dataset", "seed"], keep="last")
    frame.to_parquet(path, index=False)
    logger.info("wrote %d row(s) to %s", len(frame), path)


def summarise(path: Path) -> pd.DataFrame:
    """Mean and standard deviation per endpoint, across seeds. The table the write-up reports."""
    from admet.eval.metrics import aggregate_seeds

    frame = pd.read_parquet(path)
    rows = []
    for (dataset, metric), group in frame.groupby(["dataset", "metric"], sort=True):
        mean, deviation = aggregate_seeds(group["test_score"].tolist())
        rows.append(
            {
                "dataset": dataset,
                "metric": metric,
                "mean": mean,
                "std": deviation,
                "seeds": len(group),
            }
        )
    return pd.DataFrame(rows).sort_values("dataset", ignore_index=True)


def result_to_row(result: BaselineResult) -> dict[str, Any]:
    """Flatten for parquet."""
    return asdict(result)
