"""Figures. Every one is derived from a committed record, never from a typed-in number."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
import pandas as pd
import pytest

from admet.eval.plots import (
    LossHistory,
    gate_frame,
    plot_ablation_grid,
    plot_endpoint_comparison,
    plot_gate_heatmap,
    plot_loss_curves,
)


def test_backend_is_headless() -> None:
    """Sweeps run over SSH and on CI, where an interactive backend fails at import."""
    assert matplotlib.get_backend().lower() == "agg"


def _ablation(path: Path) -> Path:
    gates = json.dumps(
        {"gate_gnn": 0.3, "gate_lstm": 0.4, "gate_cnn": 0.2, "gate_descriptors": 0.9}
    )
    frame = pd.DataFrame(
        [
            # caco2_wang is MAE: lower is better, so gnn wins this row.
            {
                "dataset": "caco2_wang",
                "metric": "mae",
                "model": "gnn",
                "seed": 0,
                "test_score": 0.30,
                "gates": "{}",
                "regime": "scratch",
            },
            {
                "dataset": "caco2_wang",
                "metric": "mae",
                "model": "fusion_all",
                "seed": 0,
                "test_score": 0.40,
                "gates": gates,
                "regime": "scratch",
            },
            # ames is roc-auc: higher is better, so fusion_all wins this row.
            {
                "dataset": "ames",
                "metric": "roc-auc",
                "model": "gnn",
                "seed": 0,
                "test_score": 0.80,
                "gates": "{}",
                "regime": "scratch",
            },
            {
                "dataset": "ames",
                "metric": "roc-auc",
                "model": "fusion_all",
                "seed": 0,
                "test_score": 0.88,
                "gates": gates,
                "regime": "scratch",
            },
        ]
    )
    frame.to_parquet(path, index=False)
    return path


def test_gate_frame_averages_across_seeds(tmp_path: Path) -> None:
    path = _ablation(tmp_path / "ablation.parquet")
    frame = gate_frame(path)
    row = frame[frame["model"] == "fusion_all"].iloc[0]
    assert row["gate_descriptors"] == pytest.approx(0.9)


def test_gate_frame_skips_ungated_configurations(tmp_path: Path) -> None:
    """A single-path config has nothing to gate.

    Skipped rather than zero-filled: a zero would read as "this path was ignored" when the truth
    is "this path was the only one".
    """
    path = _ablation(tmp_path / "ablation.parquet")
    assert set(gate_frame(path)["model"]) == {"fusion_all"}


def test_gate_frame_refuses_a_record_without_gates(tmp_path: Path) -> None:
    path = tmp_path / "old.parquet"
    pd.DataFrame([{"dataset": "x", "model": "gnn", "test_score": 1.0}]).to_parquet(path)
    with pytest.raises(ValueError, match="no gates column"):
        gate_frame(path)


def test_gate_heatmap_is_written(tmp_path: Path) -> None:
    path = _ablation(tmp_path / "ablation.parquet")
    out = plot_gate_heatmap(path, out=tmp_path / "gates.png", model="fusion_all")
    assert out.is_file() and out.stat().st_size > 1000


def test_gate_heatmap_refuses_an_ungated_model(tmp_path: Path) -> None:
    path = _ablation(tmp_path / "ablation.parquet")
    with pytest.raises(ValueError, match="no gated runs"):
        plot_gate_heatmap(path, out=tmp_path / "g.png", model="gnn")


def test_ablation_grid_is_written(tmp_path: Path) -> None:
    path = _ablation(tmp_path / "ablation.parquet")
    out = plot_ablation_grid(path, out=tmp_path / "grid.png")
    assert out.is_file() and out.stat().st_size > 1000


def test_ablation_grid_refuses_a_record_missing_columns(tmp_path: Path) -> None:
    path = tmp_path / "bad.parquet"
    pd.DataFrame([{"dataset": "x", "test_score": 1.0}]).to_parquet(path)
    with pytest.raises(ValueError, match="missing column"):
        plot_ablation_grid(path, out=tmp_path / "g.png")


def test_loss_curves_are_written(tmp_path: Path) -> None:
    history = LossHistory(
        dataset="caco2_wang",
        model="gnn",
        seed=0,
        train_steps=[float(i) for i in range(40)],
        train_loss=[1.0 / (i + 1) for i in range(40)],
        val_steps=[float(i) for i in range(0, 40, 4)],
        val_loss=[0.9, 0.7, 0.5, 0.4, 0.45, 0.5, 0.6, 0.7, 0.8, 0.9],
    )
    out = plot_loss_curves([history], out=tmp_path / "loss.png", title="t")
    assert out.is_file() and out.stat().st_size > 1000


def test_loss_curves_refuse_an_empty_list(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no loss histories"):
        plot_loss_curves([], out=tmp_path / "loss.png")


def test_endpoint_comparison_is_written(tmp_path: Path) -> None:
    path = tmp_path / "comparison.csv"
    pd.DataFrame(
        [
            {"dataset": "caco2_wang", "metric": "mae", "relative_gap": -0.08},
            {"dataset": "ames", "metric": "roc-auc", "relative_gap": 0.02},
        ]
    ).to_csv(path, index=False)
    out = plot_endpoint_comparison(path, out=tmp_path / "gap.png")
    assert out.is_file() and out.stat().st_size > 1000


def test_endpoint_comparison_refuses_a_file_without_gaps(tmp_path: Path) -> None:
    path = tmp_path / "comparison.csv"
    pd.DataFrame([{"dataset": "x"}]).to_csv(path, index=False)
    with pytest.raises(ValueError, match="neither a gap_vs_same_class nor a relative_gap"):
        plot_endpoint_comparison(path, out=tmp_path / "gap.png")


def test_endpoint_comparison_reads_the_column_leaderboard_actually_writes(
    tmp_path: Path,
) -> None:
    """`admet eval leaderboard` writes `gap_vs_same_class`; this plot read `relative_gap`.

    Nothing produced that name, so the published-gap figure skipped every time it was asked for
    and said so in one line among the others. A figure the docs reference and nothing can draw is
    a missing result, not a warning.
    """
    path = tmp_path / "comparison.csv"
    pd.DataFrame(
        [
            {"dataset": "caco2_wang", "metric": "mae", "gap_vs_same_class": 0.126},
            {"dataset": "hia_hou", "metric": "roc-auc", "gap_vs_same_class": -0.004},
        ]
    ).to_csv(path, index=False)
    out = plot_endpoint_comparison(path, out=tmp_path / "gap.png")
    assert out.is_file() and out.stat().st_size > 1000


def test_endpoint_comparison_plots_a_shortfall_as_behind_not_ahead() -> None:
    """The two sides disagreed on the sign, so every win would have been coloured red.

    `_relative_gap` returns how far SHORT we are, positive meaning worse. The figure's axis and
    colours read positive as ahead. The plot inverts; this pins that it still does.
    """
    source = Path("src/admet/eval/plots.py").read_text(encoding="utf-8")
    assert "gaps = -frame[column].to_numpy(dtype=float) * 100.0" in source


# ── which gate quantity the heatmap plots (added 2026-12-26) ──────────────────────
def _gated_runs(path: Path, *, with_globals: bool) -> Path:
    """A record in the shape the loop writes, before or after the reparameterisation."""
    gates: dict[str, float] = {}
    for index, name in enumerate(("gnn", "lstm")):
        gates[f"gate_{name}"] = 0.5 + 0.1 * index
        # The distribution keys that `summarise_gates` adds. These are the ones a
        # `startswith("gate_")` selection wrongly treated as extra paths.
        gates[f"gate_{name}_p10"] = 0.4
        gates[f"gate_{name}_p50"] = 0.5
        gates[f"gate_{name}_p90"] = 0.6
        gates[f"gate_{name}_frac_shut"] = 0.0
        gates[f"gate_{name}_frac_open"] = 0.01
        gates[f"gate_{name}_saturation"] = 0.01
        if with_globals:
            gates[f"global_gate_{name}"] = 0.2 + 0.5 * index
    frame = pd.DataFrame(
        [
            {
                "dataset": dataset,
                "metric": "roc-auc",
                "model": "gnn_lstm",
                "seed": seed,
                "test_score": 0.8,
                "regime": "scratch",
                "gates": json.dumps(gates),
            }
            for dataset in ("ames", "bbb_martins")
            for seed in (0, 1)
        ]
    )
    frame.to_parquet(path)
    return path


def test_heatmap_plots_one_column_per_path_not_one_per_statistic(tmp_path: Path) -> None:
    """A regression test.

    `summarise_gates` added six distribution keys per path on 2026-12-26. The column selection
    was `startswith("gate_")`, so it would have plotted `gnn_p10`, `gnn_saturation` and four more
    as if each were a separate molecular representation -- seven columns per branch, all but one
    meaningless, in the figure the project calls its most interesting output.
    """
    from admet.eval.plots import gate_columns

    frame = gate_frame(_gated_runs(tmp_path / "runs.parquet", with_globals=True))
    columns, label = gate_columns(frame)

    assert columns == ["global_gate_gnn", "global_gate_lstm"]
    assert "per-endpoint" in label
    assert not any(
        suffix in column
        for column in columns
        for suffix in ("_p10", "_p50", "_p90", "_frac_", "_saturation")
    )


def test_heatmap_prefers_the_per_endpoint_gate_over_the_averaged_one(tmp_path: Path) -> None:
    """The global gate answers the question the figure asks; the mean only approximates it."""
    from admet.eval.plots import gate_columns

    frame = gate_frame(_gated_runs(tmp_path / "runs.parquet", with_globals=True))
    columns, _ = gate_columns(frame)
    assert all(column.startswith("global_gate_") for column in columns)


def test_heatmap_falls_back_for_records_written_before_the_change(tmp_path: Path) -> None:
    """The 30 pre-fix runs carry no global gate and must still plot, labelled as what they are."""
    from admet.eval.plots import gate_columns

    frame = gate_frame(_gated_runs(tmp_path / "runs.parquet", with_globals=False))
    columns, label = gate_columns(frame)

    assert columns == ["gate_gnn", "gate_lstm"]
    assert "pre-2026-12-26" in label


def test_heatmap_renders_from_a_reparameterised_record(tmp_path: Path) -> None:
    out = plot_gate_heatmap(
        _gated_runs(tmp_path / "runs.parquet", with_globals=True),
        out=tmp_path / "gates.png",
        model="gnn_lstm",
    )
    assert out.exists()
    assert out.stat().st_size > 0
