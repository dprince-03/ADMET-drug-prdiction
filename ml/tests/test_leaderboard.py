"""The published-leaderboard comparison.

The failure this guards against is a sign error. Nine of the 22 endpoints are scored by MAE, where
a larger number is worse, and thirteen by AUROC/AUPRC/Spearman, where a larger number is better. A
gap computed without consulting the direction would report every MAE loss as a win, and the phase 2
gate would pass while the pipeline was broken -- which is the one thing phase 2 exists to detect.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import yaml

from admet.eval.leaderboard import TOLERANCE, _relative_gap, compare, format_comparison
from admet.eval.metrics import METRICS

CONFIG = Path(__file__).resolve().parents[1] / "configs"
PUBLISHED = CONFIG / "leaderboard.yaml"


def _results(rows: list[dict[str, object]], path: Path) -> Path:
    pd.DataFrame(rows).to_parquet(path)
    return path


def test_gap_is_direction_aware_for_minimised_metrics() -> None:
    """Our MAE being higher than published is a shortfall, so the gap must be positive."""
    assert _relative_gap(0.30, 0.274, "mae") == pytest.approx((0.30 - 0.274) / 0.274)
    assert _relative_gap(0.30, 0.274, "mae") > 0
    # And beating the published figure reads as a negative gap.
    assert _relative_gap(0.25, 0.274, "mae") < 0


def test_gap_is_direction_aware_for_maximised_metrics() -> None:
    """Our AUROC being lower than published is a shortfall, so the gap must be positive."""
    assert _relative_gap(0.80, 0.90, "roc-auc") == pytest.approx((0.90 - 0.80) / 0.90)
    assert _relative_gap(0.80, 0.90, "roc-auc") > 0
    assert _relative_gap(0.95, 0.90, "roc-auc") < 0


def test_identical_scores_have_no_gap() -> None:
    for metric in ("mae", "roc-auc", "spearman", "pr-auc", "rmse"):
        assert _relative_gap(0.5, 0.5, metric) == pytest.approx(0.0)


def test_published_file_covers_every_endpoint_with_a_matching_metric() -> None:
    """A metric disagreement between our config and the transcription means one is a typo."""
    published = yaml.safe_load(PUBLISHED.read_text())
    benchmarks = published["benchmarks"]
    endpoints = {
        path.stem: yaml.safe_load(path.read_text()) for path in (CONFIG / "data").glob("*.yaml")
    }

    assert len(endpoints) == 22, f"expected 22 generated endpoint configs, found {len(endpoints)}"
    missing = set(endpoints) - set(benchmarks)
    assert not missing, f"no published entry transcribed for {sorted(missing)}"
    extra = set(benchmarks) - set(endpoints)
    assert not extra, f"published entry for unknown endpoint {sorted(extra)}"

    for name, entry in benchmarks.items():
        assert entry["metric"] in METRICS, f"{name}: unknown metric {entry['metric']!r}"
        assert entry["metric"] == endpoints[name]["metric"], (
            f"{name}: leaderboard says {entry['metric']!r}, our config says "
            f"{endpoints[name]['metric']!r}"
        )
        for key in ("top", "same_class"):
            assert key in entry, f"{name}: no {key} entry"
            if entry[key] is None:
                # An explicit null is allowed -- an endpoint can genuinely have no
                # comparable published entry -- but only when it is justified in place.
                # Otherwise a reference could go missing silently, which is how the
                # 2026-12-25 bioavailability_ma error would have slipped through again.
                assert key == "same_class", f"{name}: {key} may not be null"
                assert "live_page_rejected" in entry, (
                    f"{name}: same_class is null with no record of what was rejected and why"
                )
                continue
            assert isinstance(entry[key]["score"], (int, float)), f"{name}: {key} score not numeric"
            assert entry[key]["method"], f"{name}: {key} has no method name"


def test_published_file_records_its_provenance() -> None:
    """A transcribed number without a date and source is not auditable."""
    published = yaml.safe_load(PUBLISHED.read_text())
    assert published["retrieved"], "no retrieval date recorded"
    assert published["source"].startswith("https://"), "no source URL recorded"


def test_metric_disagreement_raises(tmp_path: Path) -> None:
    """Comparing an MAE result against an AUROC leaderboard entry must fail loudly."""
    path = _results(
        [
            {
                "dataset": "caco2_wang",
                "seed": 0,
                "metric": "roc-auc",  # wrong: caco2 is an MAE endpoint
                "test_score": 0.9,
                "val_score": 0.9,
            }
        ],
        tmp_path / "r.parquet",
    )
    with pytest.raises(ValueError, match="our metric is"):
        compare(path, published_path=PUBLISHED)


def test_compare_flags_a_shortfall_and_a_win(tmp_path: Path) -> None:
    """Both outcomes must be reported, a loss as readily as a win (CLAUDE.md section 4)."""
    path = _results(
        [
            # caco2_wang published same-class (XG Boost) is 0.274 MAE. 0.50 is far worse.
            {
                "dataset": "caco2_wang",
                "seed": 0,
                "metric": "mae",
                "test_score": 0.50,
                "val_score": 0.50,
            },
            # ames published same-class is 0.823 AUROC. 0.90 beats it.
            {
                "dataset": "ames",
                "seed": 0,
                "metric": "roc-auc",
                "test_score": 0.90,
                "val_score": 0.90,
            },
        ],
        tmp_path / "r.parquet",
    )
    frame = compare(path, published_path=PUBLISHED).set_index("dataset")

    assert frame.loc["caco2_wang", "gap_vs_same_class"] > TOLERANCE
    assert not frame.loc["caco2_wang", "within_tolerance"]
    assert frame.loc["ames", "gap_vs_same_class"] < 0
    assert frame.loc["ames", "within_tolerance"]

    rendered = format_comparison(frame.reset_index())
    assert "NO" in rendered
    assert "Short of same-class on: caco2_wang" in rendered


def test_an_unmatched_endpoint_is_reported_not_dropped(tmp_path: Path) -> None:
    """A result with no published counterpart must still appear, marked unmatched."""
    path = _results(
        [
            {
                "dataset": "some_new_endpoint",
                "seed": 0,
                "metric": "mae",
                "test_score": 0.4,
                "val_score": 0.4,
            }
        ],
        tmp_path / "r.parquet",
    )
    frame = compare(path, published_path=PUBLISHED)
    assert len(frame) == 1
    assert frame.iloc[0]["dataset"] == "some_new_endpoint"
    assert frame.iloc[0]["within_tolerance"] is None


def test_tree_based_comparisons_are_marked() -> None:
    """Which rows compare against an actual tree matters for reading the table honestly."""
    published = yaml.safe_load(PUBLISHED.read_text())
    trees = {
        name
        for name, entry in published["benchmarks"].items()
        if entry["same_class"] and entry["same_class"].get("is_tree")
    }
    # PPBR_AZ's rank-1 entry is literally "Gradient Boost"; caco2's rank-2 is "XG Boost".
    assert "ppbr_az" in trees
    assert "caco2_wang" in trees
    # And the MLP-on-descriptors comparisons must NOT claim to be trees.
    assert "herg" not in trees
    assert "dili" not in trees


def test_an_endpoint_with_no_same_class_reference_is_reported_not_dropped(
    tmp_path: Path,
) -> None:
    """`same_class: null` means no comparable published entry exists.

    Pinned because of the 2026-12-25 audit: `bioavailability_ma`'s entire live leaderboard page
    was found to be another benchmark's table, which left the endpoint with no same-class
    reference at all. The endpoint must still appear, carrying its top comparison, with the gap
    explicitly absent. Dropping it would hide an endpoint; substituting a figure would repeat the
    error the audit uncovered.
    """
    path = _results(
        [
            {
                "dataset": "bioavailability_ma",
                "seed": 0,
                "metric": "roc-auc",
                "test_score": 0.678,
                "val_score": 0.70,
            }
        ],
        tmp_path / "r.parquet",
    )
    frame = compare(path, published_path=PUBLISHED)

    assert len(frame) == 1, "the endpoint was dropped instead of reported"
    row = frame.iloc[0]
    assert row["dataset"] == "bioavailability_ma"
    assert row["published_same_class"] is None
    assert row["gap_vs_same_class"] is None
    assert row["within_tolerance"] is None
    # The paper's figure stands in for the rank-1 entry, so the row is not empty of reference.
    assert row["published_top"] == pytest.approx(0.748)

    # And it must render, rather than raising on a None in a float format spec.
    text = format_comparison(frame)
    assert "bioavailability_ma" in text
    assert "No comparable published entry" in text


def test_the_published_file_keeps_the_rejected_value_visible() -> None:
    """The audited-away figure stays recorded, so the correction is auditable from the config."""
    published = yaml.safe_load(PUBLISHED.read_text())
    entry = published["benchmarks"]["bioavailability_ma"]
    rejected = entry["live_page_rejected"]
    assert rejected["score"] == pytest.approx(0.942)
    assert "pgp" in rejected["reason"].lower()
    assert entry["top"]["score"] == pytest.approx(0.748), "the paper's figure must be the one used"
