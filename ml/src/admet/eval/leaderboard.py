"""Compare this project's control against the published TDC leaderboard.

The phase 2 gate: the baseline must land "within a reasonable distance of published results for the
same model class" (07-PROJECT-PLAN). This module makes that sentence executable, and reports the
cases that fail it rather than hiding them (CLAUDE.md section 4).

Nothing here is a target. The published numbers are read once, for a comparison printed at the end;
a result that moved because someone compared it with this table would be worthless, and the test
set is touched once per seed per endpoint regardless (CLAUDE.md section 5).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from admet.eval.metrics import direction

logger = logging.getLogger(__name__)

#: How far below the same-class published figure still counts as "reproducing roughly what the
#: literature reports". Expressed as a fraction of the published value, because the metrics live on
#: very different scales -- 0.05 absolute is nothing on PPBR_AZ's MAE of 7.4 and enormous on
#: CYP3A4_Veith's AUPRC.
#:
#: 15% is deliberately loose. The gate is asking whether the DATA PIPELINE is sound, not whether our
#: hyperparameters are competitive: a control that lands within 15% of its model class has clearly
#: been fed correct features and correct labels, which is the only question phase 2 answers.
TOLERANCE = 0.15


def load_published(path: Path) -> dict[str, Any]:
    """Read the transcribed leaderboard, with its provenance."""
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data


def _relative_gap(ours: float, published: float, metric: str) -> float:
    """How far short of the published figure we are, as a positive fraction. Negative means better.

    Direction-aware: for MAE a larger number is worse, for AUROC a smaller number is worse, and a
    gap computed without consulting the direction would have the sign backwards on nine endpoints.
    """
    if published == 0:
        return 0.0
    if direction(metric) == "minimise":
        return (ours - published) / abs(published)
    return (published - ours) / abs(published)


def compare(
    results: Path,
    *,
    published_path: Path,
    tolerance: float = TOLERANCE,
) -> pd.DataFrame:
    """Join our per-endpoint means onto the published figures.

    Returns one row per endpoint with our mean and standard deviation, the published top and
    same-class entries, the relative gap to same-class, and whether that gap is within tolerance.
    """
    from admet.baselines.xgb import summarise

    published = load_published(published_path)
    benchmarks = published["benchmarks"]
    ours = summarise(results)

    rows: list[dict[str, Any]] = []
    for record in ours.to_dict("records"):
        name = str(record["dataset"])
        metric = str(record["metric"])
        mean = float(record["mean"])
        std = float(record["std"])
        entry = benchmarks.get(name)
        if entry is None:
            logger.warning("%s has no published entry; reporting it unmatched", name)
            rows.append(
                {
                    "dataset": name,
                    "metric": metric,
                    "ours": round(mean, 4),
                    "ours_std": round(std, 4),
                    "published_top": None,
                    "published_same_class": None,
                    "same_class_method": None,
                    "gap_vs_same_class": None,
                    "within_tolerance": None,
                }
            )
            continue

        if entry["metric"] != metric:
            raise ValueError(
                f"{name}: our metric is {metric!r} but the leaderboard records "
                f"{entry['metric']!r}. One of the two is wrong and the comparison would be "
                f"meaningless."
            )

        same = entry["same_class"]
        gap = _relative_gap(mean, float(same["score"]), metric)
        rows.append(
            {
                "dataset": name,
                "metric": metric,
                "ours": round(mean, 4),
                "ours_std": round(std, 4),
                "published_top": same_or_none(entry.get("top")),
                "published_same_class": float(same["score"]),
                "same_class_method": str(same["method"]),
                "same_class_is_tree": bool(same.get("is_tree", False)),
                "gap_vs_same_class": round(gap, 4),
                "within_tolerance": bool(gap <= tolerance),
            }
        )

    return pd.DataFrame(rows).sort_values("dataset", ignore_index=True)


def same_or_none(entry: dict[str, Any] | None) -> float | None:
    """The score out of a leaderboard entry, or None when the entry is absent."""
    return None if entry is None else float(entry["score"])


def format_comparison(frame: pd.DataFrame, *, tolerance: float = TOLERANCE) -> str:
    """A readable table plus an honest verdict line."""
    lines = [
        f"{'endpoint':32s} {'metric':>9s} {'ours':>9s} {'±':>7s} "
        f"{'class':>9s} {'top':>7s} {'gap':>8s}  within {tolerance:.0%}",
        "-" * 100,
    ]
    for row in frame.itertuples(index=False):
        gap = row.gap_vs_same_class
        verdict = "-" if row.within_tolerance is None else ("yes" if row.within_tolerance else "NO")
        tree = "" if not getattr(row, "same_class_is_tree", False) else " *"
        lines.append(
            f"{row.dataset:32s} {row.metric:>9s} {row.ours:>9.4f} {row.ours_std:>7.4f} "
            f"{row.published_same_class:>9.3f} {row.published_top:>7.3f} "
            f"{gap:>+8.1%}  {verdict}{tree}"
        )

    matched = frame[frame["within_tolerance"].notna()]
    passing = int(matched["within_tolerance"].sum())
    lines.append("")
    lines.append(
        f"{passing}/{len(matched)} endpoints within {tolerance:.0%} of the published same-class "
        f"figure."
    )
    losses = matched.loc[~matched["within_tolerance"].astype(bool), "dataset"].tolist()
    if losses:
        lines.append(f"Short of same-class on: {', '.join(losses)}")
    lines.append("")
    lines.append(
        "* = the published comparison is a genuinely tree-based method. Unmarked rows compare "
        "against an MLP on descriptors, which is the closest entry the leaderboard publishes; "
        "those comparisons are looser than they look."
    )
    return "\n".join(lines)
