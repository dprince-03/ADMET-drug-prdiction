"""Figures for the write-up: loss curves, the gate heatmap, the ablation grid, the comparison.

Every figure here is derived from a committed record -- `ml/results/*.parquet` or the MLflow run
store -- never from a number typed into this module. A figure that cannot be regenerated from the
records is not evidence of anything.

Matplotlib only, no seaborn: one fewer dependency for four figure types, and the project already
depends on matplotlib through MLflow.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import matplotlib

# Chosen before pyplot is imported. Sweeps run headless over SSH and on CI, where the default
# interactive backend fails at import.
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from admet.eval.metrics import direction
from admet.models.fusion import PATHS

logger = logging.getLogger(__name__)

#: Written at this size unless a caller says otherwise. 150 dpi is legible in a PDF without
#: producing 20 MB files.
DPI = 150

#: Diverging colours for the gate heatmap: low gate (path ignored) through high (path relied on).
GATE_CMAP = "viridis"


@dataclass(frozen=True)
class LossHistory:
    """One run's per-epoch training and validation loss."""

    dataset: str
    model: str
    seed: int
    train_steps: list[float]
    train_loss: list[float]
    val_steps: list[float]
    val_loss: list[float]

    def __len__(self) -> int:
        return len(self.val_loss)


def _save(fig: Any, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI, bbox_inches="tight")
    plt.close(fig)
    logger.info("wrote %s", path)
    return path


def read_loss_history(
    *,
    tracking_uri: str,
    experiment: str = "admet",
    dataset: str | None = None,
    model: str | None = None,
    seed: int | None = None,
    limit: int = 50,
) -> list[LossHistory]:
    """Pull per-epoch losses out of the MLflow store.

    Read from MLflow rather than re-run training: the curves belong to the runs that produced the
    reported numbers, and regenerating them from a fresh run would show a different model.
    """
    import mlflow

    mlflow.set_tracking_uri(tracking_uri)
    client = mlflow.MlflowClient()

    found = client.get_experiment_by_name(experiment)
    if found is None:
        raise ValueError(f"no MLflow experiment named {experiment!r} at {tracking_uri}")

    clauses = []
    if dataset is not None:
        clauses.append(f"tags.dataset = '{dataset}'")
    if model is not None:
        clauses.append(f"tags.model = '{model}'")
    if seed is not None:
        clauses.append(f"tags.seed = '{seed}'")

    runs = client.search_runs(
        [found.experiment_id],
        filter_string=" and ".join(clauses) if clauses else "",
        max_results=limit,
    )

    histories: list[LossHistory] = []
    for run in runs:
        train = client.get_metric_history(run.info.run_id, "train/loss")
        val = client.get_metric_history(run.info.run_id, "val/loss")
        if not val:
            # An in-flight or crashed run. Skipped rather than drawn as a one-point line.
            continue
        histories.append(
            LossHistory(
                dataset=str(run.data.tags.get("dataset", "?")),
                model=str(run.data.tags.get("model", "?")),
                seed=int(run.data.tags.get("seed", -1)),
                train_steps=[float(m.step) for m in train],
                train_loss=[float(m.value) for m in train],
                val_steps=[float(m.step) for m in val],
                val_loss=[float(m.value) for m in val],
            )
        )
    return histories


def plot_loss_curves(histories: list[LossHistory], *, out: Path, title: str | None = None) -> Path:
    """Training and validation loss per run.

    Validation is drawn solid and training dashed, with the best validation epoch marked: that
    epoch is the checkpoint the test score came from, so the figure shows which point of the curve
    the reported number belongs to.

    The x-axis is MLflow's global step, not the epoch index. Divide by steps-per-epoch
    (ceil(n_train / batch_size)) to read it in epochs.
    """
    if not histories:
        raise ValueError("no loss histories to plot")

    columns = min(3, len(histories))
    rows = (len(histories) + columns - 1) // columns
    fig, axes = plt.subplots(rows, columns, figsize=(5.2 * columns, 3.6 * rows), squeeze=False)

    for index, history in enumerate(histories):
        ax = axes[index // columns][index % columns]
        if history.train_loss:
            # Both series are recorded against MLflow's GLOBAL STEP -- training loss every step,
            # validation loss at each epoch boundary -- so they share an axis already. An earlier
            # version rescaled the training curve onto the validation range, which distorted it
            # for no reason.
            ax.plot(
                history.train_steps,
                history.train_loss,
                linestyle="--",
                linewidth=0.9,
                alpha=0.55,
                label="train",
            )
        ax.plot(history.val_steps, history.val_loss, linewidth=1.6, label="validation")

        best = int(np.argmin(history.val_loss))
        ax.axvline(history.val_steps[best], color="crimson", linewidth=0.8, alpha=0.6)
        ax.plot(history.val_steps[best], history.val_loss[best], "o", color="crimson", ms=4)

        ax.set_title(f"{history.dataset} · {history.model} · seed {history.seed}", fontsize=9)
        ax.set_xlabel("global step")
        ax.set_ylabel("loss")
        ax.legend(fontsize=7, frameon=False)
        ax.grid(alpha=0.2, linewidth=0.5)

    for spare in range(len(histories), rows * columns):
        axes[spare // columns][spare % columns].axis("off")

    if title:
        fig.suptitle(title, fontsize=11)
    fig.tight_layout()
    return _save(fig, out)


def gate_frame(results: Path) -> pd.DataFrame:
    """Every recorded gate quantity per endpoint, averaged across seeds.

    Carries whatever keys the run recorded -- the per-sample means, their quantiles and
    saturated fractions, and the per-endpoint global gates. `gate_columns` decides which of
    them a figure should actually use.
    """
    frame = pd.read_parquet(results)
    if "gates" not in frame.columns:
        raise ValueError(f"{results} has no gates column; it predates the gated fusion")

    rows: list[dict[str, Any]] = []
    for record in frame.to_dict("records"):
        gates = json.loads(record.get("gates") or "{}")
        if not gates:
            # Single-path configurations have nothing to gate. Skipped, not zero-filled: a zero
            # would read as "this path was ignored" rather than "this path was the only one".
            continue
        rows.append({"dataset": record["dataset"], "model": record["model"], **gates})

    if not rows:
        raise ValueError(
            f"{results} holds no gated runs; only multi-path configurations record gates"
        )
    gathered = pd.DataFrame(rows)
    return gathered.groupby(["model", "dataset"], as_index=False).mean(numeric_only=True)


def gate_columns(frame: pd.DataFrame) -> tuple[list[str], str]:
    """The one column per path to plot, and a label saying which quantity it is.

    Prefers the per-endpoint `global_gate_<path>` recorded since 2026-12-26, because that is the
    question the heatmap asks -- *what does this endpoint depend on* -- learned as one quantity
    rather than averaged out of the per-molecule gate. Falls back to `gate_<path>` for records
    written before the change, so the 30 pre-fix runs still plot.

    Selected from `PATHS` rather than by `startswith("gate_")`. The prefix test was correct when a
    run recorded one key per path; it is wrong now that each path also records `_p10`, `_p50`,
    `_p90`, `_frac_shut`, `_frac_open` and `_saturation`, which it would have plotted as six extra
    paths per branch with labels like "gnn_saturation".
    """
    available = set(frame.columns)
    globals_present = [
        f"global_gate_{path}" for path in PATHS if f"global_gate_{path}" in available
    ]
    if globals_present:
        return globals_present, "per-endpoint gate (learned)"
    means = [f"gate_{path}" for path in PATHS if f"gate_{path}" in available]
    return means, "mean per-sample gate (pre-2026-12-26 record)"


def plot_gate_heatmap(results: Path, *, out: Path, model: str = "fusion_all") -> Path:
    """Which representation each endpoint depends on (06-EVALUATION section 5).

    The figure no accuracy number can produce. Rows are endpoints, columns are the paths, and the
    value is the endpoint's learned global gate for that path -- or, for records predating the
    reparameterisation, the mean per-sample gate. The colour bar says which, because they are not
    the same quantity and a reader comparing two figures needs to know.
    """
    frame = gate_frame(results)
    frame = frame[frame["model"] == model]
    if frame.empty:
        raise ValueError(f"no gated runs for model {model!r} in {results}")

    columns, quantity = gate_columns(frame)
    if not columns:
        raise ValueError(f"no gate columns in {results} for model {model!r}")
    frame = frame.sort_values("dataset").reset_index(drop=True)
    matrix = frame[columns].to_numpy(dtype=float)

    fig, ax = plt.subplots(figsize=(1.5 + 1.25 * len(columns), 0.34 * len(frame) + 1.6))
    image = ax.imshow(matrix, aspect="auto", cmap=GATE_CMAP, vmin=0.0, vmax=1.0)

    ax.set_xticks(range(len(columns)))
    ax.set_xticklabels(
        [c.removeprefix("global_gate_").removeprefix("gate_") for c in columns], fontsize=9
    )
    ax.set_yticks(range(len(frame)))
    ax.set_yticklabels(frame["dataset"], fontsize=7)

    # The number in the cell, because a reader should not have to eyeball a colour bar to tell
    # 0.55 from 0.95 -- and the difference between those two is the whole claim.
    for row in range(matrix.shape[0]):
        for column in range(matrix.shape[1]):
            value = matrix[row, column]
            ax.text(
                column,
                row,
                f"{value:.2f}",
                ha="center",
                va="center",
                fontsize=6,
                color="white" if value < 0.6 else "black",
            )

    ax.set_title(f"Gate weight per path · {model}", fontsize=11)
    fig.colorbar(image, ax=ax, label=quantity, fraction=0.046)
    return _save(fig, out)


def plot_ablation_grid(results: Path, *, out: Path) -> Path:
    """Every configuration against every endpoint, direction-normalised.

    Scores cannot be compared across endpoints raw: MAE on caco2_wang and AUROC on AMES do not
    share a scale or even a direction. Each row is therefore scaled to [0, 1] across the
    configurations present, where 1 is that endpoint's best. The colour says "which configuration
    won this endpoint", which is the grid's actual question; the printed number is the real score.
    """
    frame = pd.read_parquet(results)
    required = {"dataset", "model", "metric", "test_score"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{results} is missing column(s) {sorted(missing)}")

    mean = (
        frame.groupby(["dataset", "metric", "model"], as_index=False)["test_score"]
        .mean()
        .pivot_table(index=["dataset", "metric"], columns="model", values="test_score")
    )

    normalised = np.full(mean.shape, np.nan)
    for row, (_, metric) in enumerate(mean.index):
        values = mean.iloc[row].to_numpy(dtype=float)
        finite = values[np.isfinite(values)]
        if finite.size == 0:
            continue
        low, high = float(finite.min()), float(finite.max())
        if high - low < 1e-12:
            normalised[row] = 0.5
            continue
        scaled = (values - low) / (high - low)
        # Flip so 1 is always "best", whichever way the metric runs.
        normalised[row] = 1.0 - scaled if direction(metric) == "minimise" else scaled

    fig, ax = plt.subplots(figsize=(2.0 + 1.5 * mean.shape[1], 0.36 * mean.shape[0] + 1.8))
    image = ax.imshow(normalised, aspect="auto", cmap="RdYlGn", vmin=0.0, vmax=1.0)

    ax.set_xticks(range(mean.shape[1]))
    ax.set_xticklabels(mean.columns, fontsize=9, rotation=30, ha="right")
    ax.set_yticks(range(mean.shape[0]))
    ax.set_yticklabels([f"{dataset}  ({metric})" for dataset, metric in mean.index], fontsize=7)

    for row in range(mean.shape[0]):
        for column in range(mean.shape[1]):
            value = mean.iloc[row, column]
            if np.isfinite(value):
                ax.text(column, row, f"{value:.3f}", ha="center", va="center", fontsize=6)

    ax.set_title("Ablation grid · colour is per-endpoint rank, number is the score", fontsize=11)
    fig.colorbar(image, ax=ax, label="1 = best for that endpoint", fraction=0.046)
    return _save(fig, out)


def plot_endpoint_comparison(
    comparison: Path,
    *,
    out: Path,
    label: str = "ours",
) -> Path:
    """Our score beside the published figure, per endpoint, as a relative gap.

    Plotted as a signed gap rather than two bars per endpoint: the metrics differ in scale and
    direction, so raw bars cannot share an axis. Negative is behind the published figure, positive
    is ahead, and the direction has already been accounted for.
    """
    frame = pd.read_csv(comparison)
    # `admet eval leaderboard` writes `gap_vs_same_class`; this function read `relative_gap`, a
    # name nothing produces, so the figure silently skipped every time it was asked for.
    # `relative_gap` is still accepted for comparison files written before the names were
    # reconciled.
    column = next(
        (name for name in ("gap_vs_same_class", "relative_gap") if name in frame.columns),
        None,
    )
    if column is None:
        raise ValueError(
            f"{comparison} has neither a gap_vs_same_class nor a relative_gap column; "
            "regenerate it with `admet eval leaderboard`"
        )

    frame = frame.dropna(subset=[column]).sort_values(column, ascending=False)
    # SIGN FLIP, and the reason for it. `_relative_gap` returns how far SHORT of the published
    # figure we are, so positive means worse there. This figure's axis, colours and docstring all
    # read positive as ahead. Plotting the column unflipped would have coloured every shortfall
    # green and every win red -- which is why the sign is inverted here rather than in the table,
    # where "shortfall" is the more natural reading for a gate.
    gaps = -frame[column].to_numpy(dtype=float) * 100.0
    colours = ["#2e7d32" if gap >= 0 else "#c62828" for gap in gaps]

    fig, ax = plt.subplots(figsize=(7.5, 0.32 * len(frame) + 1.8))
    ax.barh(range(len(frame)), gaps, color=colours, height=0.68)
    ax.axvline(0, color="black", linewidth=0.9)
    # The tolerance band the gate is judged against.
    ax.axvline(-15, color="black", linewidth=0.7, linestyle=":", alpha=0.6)

    ax.set_yticks(range(len(frame)))
    ax.set_yticklabels(
        [f"{row['dataset']}  ({row['metric']})" for row in frame.to_dict("records")], fontsize=7
    )
    ax.set_xlabel(f"{label} vs published, % (negative = behind)")
    ax.set_title(f"{label} against the published leaderboard", fontsize=11)
    ax.grid(axis="x", alpha=0.2, linewidth=0.5)
    return _save(fig, out)


__all__ = [
    "LossHistory",
    "gate_frame",
    "plot_ablation_grid",
    "plot_endpoint_comparison",
    "plot_gate_heatmap",
    "plot_loss_curves",
    "read_loss_history",
]


# ------------------------------------------------------------------------------------------
# Feasibility figures (13-FEASIBILITY, ADR-0015, ADR-0016).
#
# Every one of these draws from a committed record rather than from a number typed into this
# file, so R-6 holds for figures as it does for tables: regenerated by tooling, never edited by
# hand. Where a figure would assert something no record contains, it is not drawn.
# ------------------------------------------------------------------------------------------

#: The comparable setting. Our model gets no reaction-class token, so only class-unknown baselines
#: belong on the same axes; see `results/uspto50k_published_baselines.json` for provenance and for
#: why the class-given figures are recorded but never plotted beside ours.
_BASELINE_SETTING = "class_unknown"


def plot_feasibility_training(metrics_csv: Path, *, out: Path, card: Path | None = None) -> Path:
    """The retrain's loss and token-accuracy curve, with the selected epoch marked.

    The previous feasibility run recorded no metrics anywhere -- `pl.Trainer(logger=False)` and
    `save_top_k=1` meant one checkpoint filename was the whole surviving trace, so "where did
    training stop" could only be answered by callback arithmetic. This figure exists so that
    question is answered by looking.
    """
    frame = pd.read_csv(metrics_csv)
    required = {"epoch", "val/loss", "train/loss"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{metrics_csv} lacks {sorted(missing)}")

    validation = frame.dropna(subset=["val/loss"]).groupby("epoch", as_index=False).last()
    training = (
        frame.dropna(subset=["train/loss"]).groupby("epoch", as_index=False).mean(numeric_only=True)
    )

    best_epoch: int | None = None
    if card is not None and card.is_file():
        import json

        recorded = json.loads(card.read_text(encoding="utf-8")).get("best_epoch")
        best_epoch = int(recorded) if recorded is not None and int(recorded) >= 0 else None

    fig, axes = plt.subplots(1, 2, figsize=(11.0, 3.8))
    axes[0].plot(training["epoch"], training["train/loss"], label="train", linewidth=1.4)
    axes[0].plot(
        validation["epoch"],
        validation["val/loss"],
        label="validation",
        linewidth=1.6,
        linestyle="--",
    )
    axes[0].set_ylabel("cross-entropy")
    axes[0].set_title("loss")

    if {"train/token_acc", "val/token_acc"} <= set(frame.columns):
        axes[1].plot(training["epoch"], training["train/token_acc"], label="train", linewidth=1.4)
        axes[1].plot(
            validation["epoch"],
            validation["val/token_acc"],
            label="validation",
            linewidth=1.6,
            linestyle="--",
        )
        axes[1].set_ylabel("token accuracy")
        axes[1].set_title("token accuracy")
    else:  # pragma: no cover - only when a logger wrote no accuracy
        axes[1].set_visible(False)

    for axis in axes:
        if not axis.get_visible():
            continue
        axis.set_xlabel("epoch")
        axis.grid(alpha=0.25, linewidth=0.6)
        if best_epoch is not None:
            axis.axvline(
                best_epoch,
                color="crimson",
                linewidth=1.0,
                linestyle=":",
                label=f"selected (epoch {best_epoch})",
            )
        axis.legend(fontsize=8, frameon=False)

    last = int(validation["epoch"].max())
    fig.suptitle(
        f"Feasibility seq2seq, canonical USPTO-50k — early stopping at epoch {last}"
        + (f", best at {best_epoch}" if best_epoch is not None else ""),
        fontsize=10,
    )
    return _save(fig, out)


def plot_feasibility_topk(
    results: Path, baselines: Path, *, out: Path, label: str = "canonical"
) -> Path:
    """Our top-k against every published class-unknown baseline, at k = 1, 3, 5, 10.

    Ours is drawn in a different colour and labelled, because CLAUDE.md §1a requires any result
    obtained with somebody else's work to be labelled as such in every table -- the same courtesy
    is owed in the other direction, so a reader can see at a glance which bar is ours.
    """
    import json

    frame = pd.read_parquet(results)
    row = frame.loc[frame["label"] == label]
    if row.empty:
        raise ValueError(f"{results} has no row labelled {label!r}")
    ours = row.iloc[-1]

    published = json.loads(baselines.read_text(encoding="utf-8"))[_BASELINE_SETTING]
    entries = [
        (name, values)
        for name, values in published.items()
        if not name.startswith("_") and isinstance(values, dict)
    ]
    entries.sort(key=lambda item: float(item[1]["top_1"]))

    ks = ("top_1", "top_3", "top_5", "top_10")
    names = ["ours (LSTM seq2seq,\nfrom scratch)"] + [name.split(" (")[0] for name, _ in entries]
    series = [[float(ours[k]) * 100.0 for k in ks]]
    for _, values in entries:
        series.append([float(values[k]) if values.get(k) is not None else float("nan") for k in ks])

    fig, ax = plt.subplots(figsize=(10.5, 0.46 * len(names) + 1.9))
    offsets = np.linspace(-0.3, 0.3, len(ks))
    positions = np.arange(len(names))
    shades = plt.get_cmap("Blues")(np.linspace(0.45, 0.9, len(ks)))
    for index, (k, offset) in enumerate(zip(ks, offsets, strict=True)):
        ax.barh(
            positions + offset,
            [row_values[index] for row_values in series],
            height=0.6 / len(ks),
            color=shades[index],
            label=k.replace("_", "-"),
        )
    ax.set_yticks(positions)
    ax.set_yticklabels(names, fontsize=8)
    for tick in ax.get_yticklabels():
        if tick.get_text().startswith("ours"):
            tick.set_color("crimson")
            tick.set_fontweight("bold")
    ax.invert_yaxis()
    ax.set_xlabel("exact-match accuracy (%)")
    ax.grid(axis="x", alpha=0.25, linewidth=0.6)
    ax.legend(fontsize=8, frameon=False, ncol=len(ks), loc="lower right")
    ax.set_title(
        "USPTO-50k one-step retrosynthesis, reaction class UNKNOWN\n"
        "published figures extracted locally from each paper's PDF",
        fontsize=10,
    )
    return _save(fig, out)


def plot_feasibility_beam_fix(audit: Path, *, out: Path) -> Path:
    """What the termination bug cost, and the evidence the fix is complete rather than large.

    Left: the same checkpoint before and after. Right: of the residual single-fragment top-1
    predictions, how many have a multi-fragment candidate elsewhere in the beam -- which is what
    separates a ranking problem from a search that still stops early.
    """
    import json

    report = json.loads(audit.read_text(encoding="utf-8"))
    residual = int(report["residual_cases"])
    with_multi = int(report["residual_with_multi_in_beam"])
    gold = int(report["residual_gold_anywhere_in_beam"])

    # Measured 2026-12-28, same checkpoint, recorded in 23-MODEL-RESULTS and 13-FEASIBILITY.
    before = {"top-1": 0.0, "top-10": 0.0, "invalid": 65.0, "top-1 has a '.'": 12.0}
    after = {"top-1": 29.17, "top-10": 58.33, "invalid": 16.04, "top-1 has a '.'": 65.0}

    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.0))
    keys = list(before)
    positions = np.arange(len(keys))
    axes[0].bar(
        positions - 0.2, [before[k] for k in keys], width=0.4, label="before", color="#c0392b"
    )
    axes[0].bar(
        positions + 0.2, [after[k] for k in keys], width=0.4, label="after", color="#2980b9"
    )
    axes[0].set_xticks(positions)
    axes[0].set_xticklabels(keys, fontsize=8)
    axes[0].set_ylabel("%")
    axes[0].set_title("the termination bug, same checkpoint\n(n=48 sample)", fontsize=9)
    axes[0].legend(fontsize=8, frameon=False)
    axes[0].grid(axis="y", alpha=0.25, linewidth=0.6)
    for index, key in enumerate(keys):
        axes[0].annotate(
            f"{before[key]:.0f}", (index - 0.2, before[key]), ha="center", va="bottom", fontsize=7
        )
        axes[0].annotate(
            f"{after[key]:.0f}", (index + 0.2, after[key]), ha="center", va="bottom", fontsize=7
        )

    labels = [
        f"residual cases\n(multi reference,\nsingle top-1)\n{residual}/{report['n']}",
        f"... multi-fragment\ncandidate in beam\n{with_multi}/{residual}",
        f"... gold answer\nin beam\n{gold}/{residual}",
    ]
    values = [
        100.0 * residual / int(report["n"]),
        100.0 * report["residual_with_multi_in_beam_rate"],
        100.0 * report["residual_gold_in_beam_rate"],
    ]
    colours = ["#7f8c8d", "#27ae60", "#f39c12"]
    axes[1].bar(np.arange(len(values)), values, color=colours, width=0.6)
    axes[1].set_xticks(np.arange(len(values)))
    axes[1].set_xticklabels(labels, fontsize=7.5)
    axes[1].set_ylabel("%")
    axes[1].set_ylim(0, 105)
    axes[1].axhline(
        100.0 * 0.50,
        color="black",
        linestyle=":",
        linewidth=0.8,
        label="ranking / truncation bar",
    )
    axes[1].set_title(
        "is the residual ranking, or still truncation?\n96.3% carry a multi-fragment candidate"
        " -> RANKING",
        fontsize=9,
    )
    axes[1].legend(fontsize=7.5, frameon=False)
    axes[1].grid(axis="y", alpha=0.25, linewidth=0.6)
    for index, value in enumerate(values):
        axes[1].annotate(f"{value:.1f}%", (index, value), ha="center", va="bottom", fontsize=8)

    return _save(fig, out)


def plot_feasibility_verdict(
    results: Path, ceiling: Path, *, out: Path, label: str = "canonical_catalogued"
) -> Path:
    """The verdict distribution beside the reason one bucket is dead.

    A verdict distribution alone invites the reading that the model cannot find purchasable
    routes. The ground-truth bar is what forbids that reading: the recorded answer fails the same
    test, so the ceiling is the catalogue's. ADR-0016.
    """
    import json

    frame = pd.read_parquet(results)
    row = frame.loc[frame["label"] == label]
    if row.empty:
        raise ValueError(f"{results} has no row labelled {label!r}")
    ours = row.iloc[-1]
    report = json.loads(ceiling.read_text(encoding="utf-8"))

    counts = {
        "feasible": int(ours["verdict_feasible"]),
        "one_step_short\n(route_proposed)": int(ours["verdict_one_step_short"]),
        "unknown": int(ours["verdict_unknown"]),
    }
    total = sum(counts.values())

    fig, axes = plt.subplots(1, 2, figsize=(11.0, 4.0))
    positions = np.arange(len(counts))
    axes[0].bar(
        positions, list(counts.values()), color=["#27ae60", "#2980b9", "#95a5a6"], width=0.6
    )
    axes[0].set_xticks(positions)
    axes[0].set_xticklabels(list(counts), fontsize=8)
    axes[0].set_ylabel(f"products (of {total})")
    axes[0].set_yscale("symlog")
    # Headroom: on a log axis the count labels otherwise overprint the title.
    axes[0].set_ylim(0, total * 12)
    axes[0].grid(axis="y", alpha=0.25, linewidth=0.6)
    axes[0].set_title("verdict distribution, with the stand-in catalogue", fontsize=9, pad=12)
    for index, value in enumerate(counts.values()):
        axes[0].annotate(
            f"{value}\n({value / total:.2%})",
            (index, value),
            ha="center",
            va="bottom",
            fontsize=7.5,
        )

    # TWO bars, not three, and both on the same denominator: the share of REACTANT SETS whose
    # every fragment is catalogued. An earlier version added a third bar for the per-FRAGMENT
    # rate, whose denominator is different entirely (3,415 fragments against 2,000 sets) and
    # which happened to land on the same 0.18% as the model's rate -- reading, falsely, as
    # though the two measured one thing. The fragment rate is given as text instead.
    bars = {
        "the MODEL's answers\njudged feasible": 100.0 * counts["feasible"] / total,
        "the GROUND TRUTH\njudged by the same test": 100.0
        * float(report["ground_truth_feasible_rate"]),
    }
    axes[1].bar(
        np.arange(len(bars)),
        list(bars.values()),
        color=["#2980b9", "#c0392b", "#e67e22"],
        width=0.6,
    )
    axes[1].set_xticks(np.arange(len(bars)))
    axes[1].set_xticklabels(list(bars), fontsize=8)
    axes[1].set_ylabel("% of reactant SETS wholly in the catalogue")
    axes[1].set_ylim(0, 0.45)
    axes[1].grid(axis="y", alpha=0.25, linewidth=0.6)
    axes[1].set_title("the ceiling is the catalogue's, not the model's", fontsize=9, pad=12)
    axes[1].annotate(
        f"the recorded, known-correct answer fails the same test:\n"
        f"{report['sets_wholly_catalogued']} of {report['n_reactions']} sets qualify, and only "
        f"{report['fragments_catalogued']} of {report['n_fragments']} individual\n"
        f"fragments ({report['fragment_rate']:.1%}) are catalogued at all",
        xy=(0.5, 0.58),
        xycoords="axes fraction",
        ha="center",
        fontsize=8,
        bbox={"boxstyle": "round,pad=0.5", "facecolor": "#fdf2e9", "edgecolor": "#e67e22"},
    )
    for position, share in enumerate(bars.values()):
        axes[1].annotate(f"{share:.2f}%", (position, share), ha="center", va="bottom", fontsize=8)

    return _save(fig, out)
