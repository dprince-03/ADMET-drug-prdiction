"""Per-endpoint metrics, as the benchmark defines them. MAE, Spearman, AUROC, AUPRC.

Which metric applies is read from the endpoint config, never inferred at the call site, and the
direction (minimise/maximise) travels with it so model selection cannot get it backwards.
"""

from __future__ import annotations

from typing import Final

import numpy as np
import numpy.typing as npt
from scipy.stats import spearmanr
from sklearn.metrics import average_precision_score, mean_absolute_error, roc_auc_score

#: The metric names TDC itself uses, verbatim. `roc-auc` and `pr-auc` are hyphenated in PyTDC's
#: metadata and the generated endpoint configs carry them unchanged -- rewriting them to `auroc`
#: and `auprc` here would mean the config and the code disagree about the protocol.
METRICS: Final[frozenset[str]] = frozenset({"mae", "rmse", "spearman", "roc-auc", "pr-auc"})

#: Which way is better. Model selection reads this rather than assuming, so an endpoint scored by
#: MAE is not accidentally selected for the highest value.
DIRECTION: Final[dict[str, str]] = {
    "mae": "minimise",
    "rmse": "minimise",
    "spearman": "maximise",
    "roc-auc": "maximise",
    "pr-auc": "maximise",
}


def score(
    y_true: npt.NDArray[np.float64], y_pred: npt.NDArray[np.float64], *, metric: str
) -> float:
    """Compute one endpoint's metric. Raises on an unknown metric rather than defaulting.

    Defaulting would be the dangerous behaviour: a typo in an endpoint config would silently score
    a classification task with MAE and the number would still look plausible.
    """
    if metric not in METRICS:
        raise ValueError(f"unknown metric {metric!r}; expected one of {sorted(METRICS)}")
    if len(y_true) != len(y_pred):
        raise ValueError(f"length mismatch: {len(y_true)} true vs {len(y_pred)} predicted")
    if len(y_true) == 0:
        raise ValueError("cannot score an empty prediction set")

    if metric == "mae":
        return float(mean_absolute_error(y_true, y_pred))
    if metric == "rmse":
        return float(np.sqrt(np.mean((y_true - y_pred) ** 2)))
    if metric == "spearman":
        # Spearman is undefined when either side is constant; report 0.0 rather than NaN so a
        # degenerate fold does not poison the mean across seeds.
        if np.std(y_true) == 0 or np.std(y_pred) == 0:
            return 0.0
        return float(spearmanr(y_true, y_pred).statistic)
    if metric == "roc-auc":
        return float(roc_auc_score(y_true, y_pred))
    return float(average_precision_score(y_true, y_pred))


def direction(metric: str) -> str:
    """``minimise`` or ``maximise`` for a metric. Raises rather than guessing."""
    if metric not in DIRECTION:
        raise ValueError(f"unknown metric {metric!r}; expected one of {sorted(METRICS)}")
    return DIRECTION[metric]


def is_better(candidate: float, incumbent: float, *, metric: str) -> bool:
    """Whether ``candidate`` beats ``incumbent`` under this metric's direction."""
    return candidate < incumbent if direction(metric) == "minimise" else candidate > incumbent


def aggregate_seeds(scores: list[float]) -> tuple[float, float]:
    """Mean and standard deviation across the five seeds. Both are always reported.

    The standard deviation uses ``ddof=1`` -- the sample estimate -- because five seeds are a
    sample of the possible splits, not the population. TDC reports it the same way, so a figure
    computed with ``ddof=0`` would be systematically smaller than the published one and would
    make our spread look tighter than it is.
    """
    if not scores:
        raise ValueError("cannot aggregate an empty list of scores")
    values = np.asarray(scores, dtype=np.float64)
    if len(values) == 1:
        return float(values[0]), 0.0
    return float(values.mean()), float(values.std(ddof=1))
