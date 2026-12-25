"""Metrics, and the direction that travels with them.

The direction matters as much as the value: an endpoint scored by MAE whose model is selected for
the highest score would be tuned backwards, and the number would still look like a number.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import yaml

from admet.eval.metrics import METRICS, aggregate_seeds, direction, is_better, score

CONFIG_DIR = Path(__file__).resolve().parents[1] / "configs"


def test_mae_is_exact() -> None:
    y = np.array([1.0, 2.0, 3.0])
    p = np.array([1.5, 2.0, 2.0])
    assert score(y, p, metric="mae") == pytest.approx((0.5 + 0.0 + 1.0) / 3)


def test_perfect_prediction_scores_perfectly() -> None:
    y = np.array([1.0, 2.0, 3.0, 4.0])
    assert score(y, y, metric="mae") == pytest.approx(0.0)
    assert score(y, y, metric="spearman") == pytest.approx(1.0)


def test_roc_auc_uses_probabilities_not_labels() -> None:
    """Hard labels discard the ranking information AUROC exists to measure."""
    y = np.array([0.0, 0.0, 1.0, 1.0])
    probabilities = np.array([0.1, 0.4, 0.6, 0.9])
    hard = np.array([0.0, 0.0, 1.0, 1.0])
    assert score(y, probabilities, metric="roc-auc") == pytest.approx(1.0)
    assert score(y, hard, metric="roc-auc") == pytest.approx(1.0)
    # A model that ranks correctly but is badly calibrated still scores 1.0 on probabilities.
    squashed = np.array([0.50, 0.51, 0.52, 0.53])
    assert score(y, squashed, metric="roc-auc") == pytest.approx(1.0)


def test_pr_auc_is_average_precision() -> None:
    y = np.array([0.0, 1.0, 1.0, 0.0])
    p = np.array([0.1, 0.9, 0.8, 0.2])
    assert score(y, p, metric="pr-auc") == pytest.approx(1.0)


def test_spearman_on_constant_input_is_zero_not_nan() -> None:
    """A degenerate fold must not poison the mean across seeds with a NaN."""
    y = np.array([1.0, 1.0, 1.0, 1.0])
    p = np.array([0.2, 0.4, 0.6, 0.8])
    value = score(y, p, metric="spearman")
    assert value == 0.0
    assert not np.isnan(value)


def test_unknown_metric_raises_rather_than_defaulting() -> None:
    """A typo in an endpoint config must not silently score a classifier with MAE."""
    y = np.array([0.0, 1.0])
    with pytest.raises(ValueError, match="unknown metric"):
        score(y, y, metric="auroc")  # TDC spells it roc-auc
    with pytest.raises(ValueError, match="unknown metric"):
        direction("auprc")


def test_empty_and_mismatched_inputs_are_refused() -> None:
    with pytest.raises(ValueError, match="length mismatch"):
        score(np.array([1.0]), np.array([1.0, 2.0]), metric="mae")
    with pytest.raises(ValueError, match="empty"):
        score(np.array([]), np.array([]), metric="mae")


@pytest.mark.parametrize(
    ("metric", "expected"),
    [
        ("mae", "minimise"),
        ("rmse", "minimise"),
        ("spearman", "maximise"),
        ("roc-auc", "maximise"),
        ("pr-auc", "maximise"),
    ],
)
def test_direction_is_correct(metric: str, expected: str) -> None:
    assert direction(metric) == expected


def test_is_better_respects_direction() -> None:
    """The specific mistake this prevents: selecting the largest MAE as the best model."""
    assert is_better(0.30, 0.40, metric="mae")
    assert not is_better(0.40, 0.30, metric="mae")
    assert is_better(0.80, 0.70, metric="roc-auc")
    assert not is_better(0.70, 0.80, metric="roc-auc")


def test_every_endpoint_config_declares_a_known_metric() -> None:
    """The configs are generated from PyTDC's metadata; a drift there must fail loudly."""
    for path in sorted((CONFIG_DIR / "data").glob("*.yaml")):
        entry = yaml.safe_load(path.read_text())
        assert entry["metric"] in METRICS, f"{path.stem}: unknown metric {entry['metric']!r}"
        # The generated `direction` field and the metric's own direction must agree, or model
        # selection and the report would disagree about which way is better.
        assert entry["direction"] == direction(entry["metric"]), (
            f"{path.stem}: config says {entry['direction']} but {entry['metric']} is "
            f"{direction(entry['metric'])}"
        )


def test_aggregate_uses_the_sample_standard_deviation() -> None:
    """ddof=1, because five seeds are a sample of possible splits, not the population."""
    scores = [1.0, 2.0, 3.0, 4.0, 5.0]
    mean, deviation = aggregate_seeds(scores)
    assert mean == pytest.approx(3.0)
    assert deviation == pytest.approx(np.std(scores, ddof=1))
    assert deviation != pytest.approx(np.std(scores, ddof=0))


def test_aggregate_single_seed_has_zero_spread() -> None:
    mean, deviation = aggregate_seeds([0.42])
    assert mean == pytest.approx(0.42)
    assert deviation == 0.0


def test_aggregate_refuses_an_empty_list() -> None:
    with pytest.raises(ValueError, match="empty"):
        aggregate_seeds([])
