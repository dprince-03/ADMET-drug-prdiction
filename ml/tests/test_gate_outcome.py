"""The pre-registered gate criterion and the over-correction guard.

Both decide whether 88 training runs proceed and how their result is read, so both need to be
wrong-able. The failure that matters is a criterion that returns the same verdict whatever the
numbers -- which is exactly what pre-registration is meant to prevent, and exactly what an
untested criterion silently becomes.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


outcome = _load("analyse_gate_outcome")
health = _load("check_gate_health")

ENDPOINTS = [
    ("ames", "roc-auc", 0.80),
    ("bbb_martins", "roc-auc", 0.86),
    ("caco2_wang", "mae", 0.40),
    ("clearance_hepatocyte_az", "spearman", 0.35),
    ("clearance_microsome_az", "spearman", 0.46),
    ("bioavailability_ma", "roc-auc", 0.66),
]


def _frame(
    *,
    gain: float = 0.0,
    saturation: float | None = None,
    spread: float = 0.0,
    global_gates: tuple[float, float] = (0.58, 0.44),
) -> pd.DataFrame:
    """A record in the shape the loop writes. `saturation=None` means a pre-fix record."""
    rows = []
    for name, metric, base in ENDPOINTS:
        sign = -1 if metric == "mae" else 1
        for seed in range(5):
            gates: dict[str, float] = {
                "gate_gnn": 0.5 + spread * (seed - 2) / 2,
                "gate_lstm": 0.5,
            }
            if saturation is not None:
                for path in ("gnn", "lstm"):
                    gates[f"gate_{path}_saturation"] = saturation
                    gates[f"gate_{path}_frac_shut"] = 0.0
                gates["global_gate_gnn"], gates["global_gate_lstm"] = global_gates
            rows.append(
                {
                    "dataset": name,
                    "seed": seed,
                    "metric": metric,
                    "test_score": base + sign * gain,
                    "model": "gnn_lstm",
                    "gates": json.dumps(gates),
                }
            )
    return pd.DataFrame(rows)


# ── the pre-registered criterion ────────────────────────────────────────────────
def test_a_clear_improvement_with_unsaturated_gates_confirms() -> None:
    got, _, _ = outcome.verdict(_frame(), _frame(gain=0.04, saturation=0.05))
    assert got == "CONFIRMS"


def test_a_flat_result_with_unsaturated_gates_refutes() -> None:
    """The fix worked mechanically and bought nothing. This must be reachable, or the criterion
    cannot be wrong and is not a criterion."""
    got, _, _ = outcome.verdict(_frame(), _frame(gain=0.0, saturation=0.05))
    assert got == "REFUTES"


def test_a_worse_result_also_refutes() -> None:
    got, _, _ = outcome.verdict(_frame(), _frame(gain=-0.03, saturation=0.05))
    assert got == "REFUTES"


def test_scores_up_but_still_saturated_is_ambiguous_not_a_confirmation() -> None:
    """The collapse is still present, so the gain cannot be attributed to removing it."""
    got, reasons, _ = outcome.verdict(_frame(), _frame(gain=0.04, saturation=0.80))
    assert got == "AMBIGUOUS"
    assert any("cannot be attributed" in r for r in reasons)


def test_a_gain_below_the_pre_registered_effect_is_ambiguous() -> None:
    """Right direction, magnitude under threshold. Not allowed to read as success."""
    got, _, _ = outcome.verdict(_frame(), _frame(gain=0.012, saturation=0.05))
    assert got == "AMBIGUOUS"


def test_every_global_gate_pinned_is_reported_as_over_correction() -> None:
    got, _, _ = outcome.verdict(
        _frame(), _frame(gain=0.04, saturation=0.05, global_gates=(0.99, 0.004))
    )
    assert got == "OVER-CORRECTED"


def test_gains_are_direction_normalised_so_a_lower_mae_counts_as_better() -> None:
    _, _, m = outcome.verdict(_frame(), _frame(gain=0.04, saturation=0.05))
    assert m["gains"]["caco2_wang"] == pytest.approx(0.04, abs=1e-6)


def test_unstable_gates_across_seeds_block_a_confirmation() -> None:
    """A gate still taking a different value per seed has not stopped switching."""
    got, reasons, _ = outcome.verdict(_frame(), _frame(gain=0.04, saturation=0.05, spread=0.6))
    assert got == "AMBIGUOUS"
    assert any("cross-seed" in r for r in reasons)


def test_the_thresholds_are_the_ones_that_were_pre_registered() -> None:
    """Pins the numbers so loosening one to fit a result is a visible diff, not a tweak."""
    assert outcome.CONFIRM_MIN_GAIN == 0.020
    assert outcome.REFUTE_MAX_GAIN == 0.005
    assert outcome.MAX_SATURATION == 0.20
    assert outcome.MAX_CROSS_SEED_SD == 0.15
    assert outcome.OVER_CORRECTED_EDGE == 0.05


# ── the over-correction guard ───────────────────────────────────────────────────
def _write(tmp_path: Path, frame: pd.DataFrame) -> Path:
    path = tmp_path / "post.parquet"
    frame.to_parquet(path)
    return path


def test_the_guard_passes_a_gate_that_weights_rather_than_switches(tmp_path: Path) -> None:
    path = _write(tmp_path, _frame(saturation=0.05))
    assert health.main(["--results", str(path)]) == 0


def test_the_guard_halts_on_a_gate_pinned_at_both_extremes(tmp_path: Path) -> None:
    """The case this exists for: 10x LR with no decay driving the gate to the opposite pin."""
    path = _write(tmp_path, _frame(saturation=0.05, global_gates=(0.995, 0.002)))
    assert health.main(["--results", str(path)]) == 1


def test_the_guard_halts_when_the_collapse_is_still_present(tmp_path: Path) -> None:
    path = _write(tmp_path, _frame(saturation=0.85))
    assert health.main(["--results", str(path)]) == 1


def test_one_pinned_path_is_a_note_not_a_halt(tmp_path: Path) -> None:
    """An endpoint may genuinely not need a branch. Uniformity is the fault, not extremity."""
    path = _write(tmp_path, _frame(saturation=0.05, global_gates=(0.98, 0.45)))
    assert health.main(["--results", str(path)]) == 0


def test_the_guard_refuses_a_pre_fix_record_rather_than_passing_it(tmp_path: Path) -> None:
    """Exit 2. A pre-fix record has no saturation keys; reading that as healthy would wave the
    whole wave through on a file that cannot answer the question."""
    path = _write(tmp_path, _frame(saturation=None))
    assert health.main(["--results", str(path)]) == 2


def test_the_guard_refuses_a_missing_file(tmp_path: Path) -> None:
    assert health.main(["--results", str(tmp_path / "nope.parquet")]) == 2
