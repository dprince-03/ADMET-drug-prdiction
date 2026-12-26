"""Markdown tables generated from the committed records (R-6: never edited by hand).

Every number printed here is read from `ml/results/*.parquet`. Nothing is typed in, so a table in
the docs can always be regenerated and compared against the record that produced it.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from admet.eval.metrics import direction

logger = logging.getLogger(__name__)


#: What identifies one run. `write_results` keys on these four, and so does every table built
#: from the merged record. A key is unique or the record is ambiguous -- see `_reject_collisions`.
RUN_IDENTITY = ("dataset", "seed", "model", "regime")

#: Column added while merging so a collision can name the files that caused it, then dropped.
_SOURCE = "_source_file"


def _reject_collisions(merged: pd.DataFrame) -> None:
    """Halt if two rows claim the same run.

    Identity lives in the COLUMNS, not the filename. On 2026-12-26 the pre-gate-fix `gnn_lstm`
    record was renamed to `ablation_gnn_lstm_pregate.parquet` on the assumption that the new name
    separated it from the post-fix runs. It did not: both files still said
    `model=gnn_lstm, regime=scratch`, so the merged table carried ten rows for five seeds and
    `summarise_runs` would have averaged a gate-collapsed run with a fixed one and reported a
    number that described neither condition. Renaming a file changes nothing a reader sees.

    So the reader refuses an ambiguous record instead of averaging across it. A configuration
    that is a different experimental condition gets a distinct `regime`.
    """
    keys = [column for column in RUN_IDENTITY if column in merged.columns]
    if not keys:
        return
    collisions = merged[merged.duplicated(subset=keys, keep=False)]
    if collisions.empty:
        return

    detail = []
    for key, group in collisions.groupby(keys, sort=True):
        values = key if isinstance(key, tuple) else (key,)
        where = ", ".join(sorted(str(name) for name in group.get(_SOURCE, pd.Series(["?"]))))
        detail.append(f"  {dict(zip(keys, values, strict=True))} <- {where}")
    raise ValueError(
        f"{len(collisions)} row(s) share a run identity {tuple(keys)}. Two experimental "
        "conditions are wearing one label, and averaging them would report neither. Give one of "
        "them a distinct `regime`.\n" + "\n".join(detail[:20])
    )


def read_runs(path: Path) -> pd.DataFrame:
    """Read a training record: one parquet, or a directory of per-configuration parquets.

    The grid runs configurations CONCURRENTLY, and `write_results` is a read-modify-write on one
    file -- two runs finishing together would have the second silently overwrite the first's row.
    Each configuration therefore owns its own file, and they are merged only for reading, which
    no process does while writing.

    Refuses a record in which one run appears twice (`test_read_runs_refuses_a_record_that_claims
    _one_run_twice`), because the tables built from it average over the duplicates silently.
    """
    path = Path(path)
    if path.is_dir():
        files = sorted(path.glob("ablation_*.parquet"))
        if not files:
            raise FileNotFoundError(f"no ablation_*.parquet under {path}")
        frames = []
        for file in files:
            frame = pd.read_parquet(file)
            frame[_SOURCE] = file.name
            frames.append(frame)
        merged = pd.concat(frames, ignore_index=True)
        _reject_collisions(merged)
        logger.info("merged %d configuration file(s): %d rows", len(files), len(merged))
        return merged.drop(columns=[_SOURCE])
    frame = pd.read_parquet(path)
    _reject_collisions(frame)
    return frame


def merge_to(path: Path, out: Path) -> Path:
    """Write the merged view, for tools and docs that want a single file."""
    frame = read_runs(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(out, index=False)
    logger.info("merged record written to %s (%d rows)", out, len(frame))
    return out


def summarise_runs(path: Path) -> pd.DataFrame:
    """Mean and standard deviation per (endpoint, configuration)."""
    frame = read_runs(path)
    keys = ["dataset", "metric"]
    for column in ("model", "regime"):
        if column in frame.columns:
            keys.append(column)

    grouped = (
        frame.groupby(keys)["test_score"]
        .agg(["mean", "std", "count"])
        .reset_index()
        .rename(columns={"count": "seeds"})
    )
    # A single seed has no spread; NaN would print as "nan ± nan" and read as missing data.
    grouped["std"] = grouped["std"].fillna(0.0)
    return grouped.sort_values(["dataset", *keys[2:]]).reset_index(drop=True)


def compare_to_baseline(
    runs: Path, baseline: Path, *, model: str | None = None, regime: str = "scratch"
) -> pd.DataFrame:
    """Every endpoint, model against the XGBoost control, direction-aware.

    `wins` is True when the model is better than the control by that metric's own direction. It is
    reported for every endpoint including the losses -- which is the point (CLAUDE.md section 4).
    """
    model_runs = summarise_runs(runs)
    if "regime" in model_runs.columns:
        model_runs = model_runs[model_runs["regime"] == regime]
    if model is not None and "model" in model_runs.columns:
        model_runs = model_runs[model_runs["model"] == model]

    control = summarise_runs(baseline).rename(
        columns={"mean": "baseline_mean", "std": "baseline_std", "seeds": "baseline_seeds"}
    )
    control = control[["dataset", "metric", "baseline_mean", "baseline_std", "baseline_seeds"]]

    merged = model_runs.merge(control, on="dataset", how="outer", suffixes=("", "_control"))
    # An endpoint the model has not reached yet has no metric on its own side; the control knows
    # it, and "nan" in that column would read as missing data rather than as work not yet done.
    if "metric_control" in merged.columns:
        merged["metric"] = merged["metric"].fillna(merged["metric_control"])
        merged = merged.drop(columns=["metric_control"])

    def _wins(row: pd.Series) -> bool | None:
        if pd.isna(row.get("mean")) or pd.isna(row.get("baseline_mean")):
            return None
        if direction(str(row["metric"])) == "minimise":
            return bool(row["mean"] < row["baseline_mean"])
        return bool(row["mean"] > row["baseline_mean"])

    merged["wins"] = [_wins(pd.Series(row)) for row in merged.to_dict("records")]
    merged["delta"] = merged["mean"] - merged["baseline_mean"]
    return merged.sort_values("dataset").reset_index(drop=True)


def markdown_table(frame: pd.DataFrame, *, title: str) -> str:
    """A comparison frame as a markdown table, losses marked."""
    lines = [
        f"### {title}",
        "",
        "| Endpoint | Metric | Model | Control | Δ | Verdict |",
        "|---|---|---|---:|---:|---|",
    ]
    wins = losses = unknown = 0

    for row in frame.to_dict("records"):
        dataset = row["dataset"]
        metric = row.get("metric", "?")

        if pd.isna(row.get("mean")):
            model_cell = "—"
        else:
            model_cell = f"{row['mean']:.4f} ± {row['std']:.4f} (n={int(row['seeds'])})"

        control_cell = (
            "—" if pd.isna(row.get("baseline_mean")) else f"{row['baseline_mean']:.4f}"
        )

        verdict = row.get("wins")
        if verdict is None or pd.isna(verdict):
            mark, delta = "not yet run", "—"
            unknown += 1
        else:
            mark = "**win**" if verdict else "loss"
            delta = f"{row['delta']:+.4f}"
            if verdict:
                wins += 1
            else:
                losses += 1

        lines.append(
            f"| {dataset} | {metric} | {model_cell} | {control_cell} | {delta} | {mark} |"
        )

    lines.extend(
        [
            "",
            f"**{wins} win(s), {losses} loss(es)**"
            + (f", {unknown} endpoint(s) not yet run." if unknown else "."),
        ]
    )
    return "\n".join(lines)


def gate_table(runs: Path, *, model: str = "fusion_all") -> str:
    """Mean gate per path per endpoint, as markdown."""
    from admet.eval.plots import gate_frame

    try:
        frame = gate_frame(runs)
    except ValueError:
        # A record holding only single-path configurations has nothing to gate. That is an
        # ordinary state while the grid is partway through, not an error worth aborting a report.
        return f"_No gated runs recorded for `{model}` yet._"

    frame = frame[frame["model"] == model]
    if frame.empty:
        return f"_No gated runs recorded for `{model}` yet._"

    columns = [column for column in frame.columns if column.startswith("gate_")]
    header = " | ".join(column.removeprefix("gate_") for column in columns)
    lines = [
        f"### Gate weights · {model}",
        "",
        f"| Endpoint | {header} |",
        "|---" * (len(columns) + 1) + "|",
    ]
    for row in frame.sort_values("dataset").to_dict("records"):
        values = " | ".join(f"{row[column]:.3f}" for column in columns)
        lines.append(f"| {row['dataset']} | {values} |")
    return "\n".join(lines)


__all__ = [
    "compare_to_baseline",
    "gate_table",
    "markdown_table",
    "merge_to",
    "read_runs",
    "summarise_runs",
]
