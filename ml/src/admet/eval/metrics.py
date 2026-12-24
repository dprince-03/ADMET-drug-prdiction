"""Per-endpoint metrics, as the benchmark defines them. MAE, Spearman, AUROC, AUPRC.

Which metric applies is read from the endpoint config, never inferred at the call site, and the
direction (minimise/maximise) travels with it so model selection cannot get it backwards.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt


def score(
    y_true: npt.NDArray[np.float64], y_pred: npt.NDArray[np.float64], *, metric: str
) -> float:
    """Compute one endpoint's metric. Raises on an unknown metric rather than defaulting."""
    raise NotImplementedError


def aggregate_seeds(scores: list[float]) -> tuple[float, float]:
    """Mean and standard deviation across the five seeds. Both are always reported."""
    raise NotImplementedError
