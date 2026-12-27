"""The pre-registered gate criterion and the over-correction guard.

Both decide whether 88 training runs proceed and how their result is read, so both need to be
wrong-able. The failure that matters is a criterion that returns the same verdict whatever the
numbers -- which is exactly what pre-registration is meant to prevent, and exactly what an
untested criterion silently becomes.
"""

from __future__ import annotations

import importlib.util
import json
import statistics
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
    per_sample_spread: float = 0.55,
    frac_shut: float = 0.0,
    collapsed_seeds: tuple[int, ...] = (),
    global_gates: tuple[float, float] = (0.58, 0.44),
) -> pd.DataFrame:
    """A record in the shape the loop writes. `saturation=None` means a pre-fix record.

    `per_sample_spread` is p90 - p10, which is the criterion as of 2026-12-27; `saturation` is
    still written because the loop writes it, and is no longer what the per-sample gate is judged
    on. `collapsed_seeds` pins specific seeds flat, to test that averaging does not hide them.
    """
    rows = []
    for name, metric, base in ENDPOINTS:
        sign = -1 if metric == "mae" else 1
        for seed in range(5):
            gates: dict[str, float] = {
                "gate_gnn": 0.5 + spread * (seed - 2) / 2,
                "gate_lstm": 0.5,
            }
            if saturation is not None:
                this_spread = 0.01 if seed in collapsed_seeds else per_sample_spread
                for path in ("gnn", "lstm"):
                    gates[f"gate_{path}_saturation"] = saturation
                    gates[f"gate_{path}_frac_shut"] = frac_shut
                    gates[f"gate_{path}_p10"] = max(0.0, 0.5 - this_spread / 2)
                    gates[f"gate_{path}_p90"] = min(1.0, 0.5 + this_spread / 2)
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


def test_scores_up_but_the_gate_is_not_routing_is_ambiguous_not_a_confirmation() -> None:
    """The collapse is still present, so the gain cannot be attributed to removing it.

    Revised 2026-12-27: "still present" now means the per-sample gate gives every molecule the
    same weight, not that `saturation` is high. A gate with saturation 0.80 and a p90-p10 spread
    of 0.55 is routing sharply, which is what a per-sample gate is for -- see
    `test_high_saturation_with_a_wide_spread_is_not_a_collapse`.
    """
    got, reasons, _ = outcome.verdict(
        _frame(), _frame(gain=0.04, saturation=0.80, per_sample_spread=0.01)
    )
    assert got == "AMBIGUOUS"
    assert any("cannot be attributed" in r for r in reasons)


def test_high_saturation_with_a_wide_spread_is_not_a_collapse() -> None:
    """The distinction the retired metric could not draw, and that cost a wave.

    Identical saturation to the test above; the only difference is that the gate distinguishes
    molecules. That must read as a confirmation, not as a collapse.
    """
    got, _, measurements = outcome.verdict(
        _frame(), _frame(gain=0.04, saturation=0.80, per_sample_spread=0.55)
    )
    assert got == "CONFIRMS"
    assert measurements["mean_saturation"] == pytest.approx(0.80)
    assert measurements["failing_cells"] == []


def test_one_collapsed_seed_in_five_does_not_read_as_a_collapse() -> None:
    """Averaging across seeds is what hid `caco2_wang` seed 2; counting cells does not.

    Two of ten cells fail, which is below the one-third halt line, so the verdict stands while the
    bad seed is still named in the measurements.
    """
    got, _, measurements = outcome.verdict(
        _frame(), _frame(gain=0.04, saturation=0.40, collapsed_seeds=(2,))
    )
    assert got == "CONFIRMS"
    assert measurements["failing_fraction"] == pytest.approx(2 / 10)
    assert any("seed 2" in cell for cell in measurements["failing_cells"])


def test_the_probe_s_single_endpoint_cannot_confirm_anything() -> None:
    """One endpoint satisfies `MIN_FRACTION_IMPROVED` trivially at 1/1. It must not CONFIRM."""
    post = _frame(gain=0.07, saturation=0.40)
    post = post[post["dataset"] == "caco2_wang"]

    got, reasons, _ = outcome.verdict(_frame(), post)

    assert got == "INSUFFICIENT DATA"
    assert any("6 overlapping endpoints" in r for r in reasons)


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
    assert outcome.MAX_CROSS_SEED_SD == 0.15
    assert outcome.OVER_CORRECTED_EDGE == 0.05
    assert outcome.MIN_FRACTION_IMPROVED == 4 / 6
    # Revised 2026-12-27, replacing MAX_SATURATION = 0.20. Mirrored in check_gate_health.py.
    assert outcome.MIN_SPREAD == 0.15
    assert outcome.MAX_FRAC_SHUT == 0.30
    assert outcome.MAX_FAILING_CELLS == 1 / 3
    assert outcome.MIN_ENDPOINTS_TO_JUDGE == 4
    assert not hasattr(outcome, "MAX_SATURATION"), (
        "saturation was retired as a per-sample criterion; a surviving threshold invites its reuse"
    )


def test_the_two_scripts_agree_on_the_routing_thresholds() -> None:
    """Deliberately duplicated literals, so they must be checked for drift rather than imported.

    Importing would mean editing the pre-registered file could quietly loosen the guard too.
    """
    assert health.MIN_SPREAD == outcome.MIN_SPREAD
    assert health.MAX_FRAC_SHUT == outcome.MAX_FRAC_SHUT
    assert health.MAX_FAILING_CELLS == outcome.MAX_FAILING_CELLS
    assert health.OVER_CORRECTED_EDGE == outcome.OVER_CORRECTED_EDGE


def test_the_guard_pins_its_own_global_thresholds() -> None:
    assert health.MIN_GLOBAL_DISTANCE == 0.05
    assert health.MAX_GLOBAL_CROSS_SEED_SD == 0.10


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
    """Every cell flat: the gate gives every molecule the same weight on every seed."""
    path = _write(tmp_path, _frame(saturation=0.85, per_sample_spread=0.01))
    assert health.main(["--results", str(path)]) == 1


def test_the_guard_passes_a_sharply_routing_gate_whatever_its_saturation(tmp_path: Path) -> None:
    """The regression that cost a wave: saturation 0.85 with a wide spread is healthy."""
    path = _write(tmp_path, _frame(saturation=0.85, per_sample_spread=0.55))
    assert health.main(["--results", str(path)]) == 0


def test_the_guard_halts_when_a_branch_is_shut_for_most_molecules(tmp_path: Path) -> None:
    path = _write(tmp_path, _frame(saturation=0.30, frac_shut=0.60))
    assert health.main(["--results", str(path)]) == 1


def test_the_guard_halts_when_no_global_gate_left_its_initialisation(tmp_path: Path) -> None:
    """The failure the 10x learning rate was introduced to fix, in its unfixed state."""
    path = _write(tmp_path, _frame(saturation=0.30, global_gates=(0.501, 0.499)))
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


# ── the second pre-registered question: does the WARMUP pay? ────────────────────
# Declared 2026-12-27 before the 22-endpoint sweep. The warmup's claim is about the worst case
# (no seed collapses early), not about the mean, so it is judged on both axes.
def _arm(
    scores: dict[str, list[float]],
    *,
    collapsed_seeds: tuple[int, ...] = (),
    frac_shut: float = 0.0,
) -> pd.DataFrame:
    """An arm with REAL per-seed variance, so a pooled sd exists to standardise against.

    `_frame` gives every seed the same score, which is fine for a criterion that averages raw
    differences and useless for one that divides by seed noise -- the pooled sd would be zero.
    """
    metrics = {name: metric for name, metric, _ in ENDPOINTS}
    rows = []
    for name, seed_scores in scores.items():
        for seed, score in enumerate(seed_scores):
            this_spread = 0.01 if seed in collapsed_seeds else 0.55
            gates: dict[str, float] = {"global_gate_gnn": 0.58, "global_gate_lstm": 0.44}
            for path in ("gnn", "lstm"):
                gates[f"gate_{path}"] = 0.5
                gates[f"gate_{path}_saturation"] = 0.10
                gates[f"gate_{path}_frac_shut"] = frac_shut
                gates[f"gate_{path}_p10"] = max(0.0, 0.5 - this_spread / 2)
                gates[f"gate_{path}_p90"] = min(1.0, 0.5 + this_spread / 2)
            rows.append(
                {
                    "dataset": name,
                    "seed": seed,
                    "metric": metrics[name],
                    "test_score": score,
                    "model": "gnn_lstm",
                    "gates": json.dumps(gates),
                }
            )
    return pd.DataFrame(rows)


def _four(base: float, *, shift: float = 0.0) -> dict[str, list[float]]:
    """Four roc-auc endpoints, five seeds each, sd ~0.02, shifted by `shift`."""
    offsets = [-0.03, -0.01, 0.0, 0.01, 0.03]
    return {
        name: [base + shift + o for o in offsets]
        for name, metric, _ in ENDPOINTS
        if metric == "roc-auc"
    } | {"clearance_hepatocyte_az": [base + shift + o for o in offsets]}


def test_the_warmup_thresholds_are_pre_registered() -> None:
    """Pinned for the same reason as the others: loosening one must be a visible diff."""
    assert outcome.WARMUP_MATERIAL_EFFECT == 0.5


def test_a_single_endpoint_cannot_judge_the_warmup() -> None:
    """The prewarmup arm exists on caco2_wang alone. One endpoint read CONFIRMS once already."""
    one = {"caco2_wang": [0.34, 0.35, 0.36, 0.37, 0.38]}
    got, reasons, _ = outcome.warmup_verdict(_arm(one), _arm(one))
    assert got == "INSUFFICIENT DATA"
    assert any("prewarmup arm" in r for r in reasons)


def test_the_warmup_is_free_when_the_collapse_goes_and_the_score_holds() -> None:
    """The honest expected outcome: it fixes the tail and does not move the mean."""
    got, _, _ = outcome.warmup_verdict(
        _arm(_four(0.80), collapsed_seeds=(2,)), _arm(_four(0.80))
    )
    assert got == "FREE"


def test_the_warmup_pays_when_the_score_rises_beyond_half_a_seed_width() -> None:
    got, _, measure = outcome.warmup_verdict(
        _arm(_four(0.80), collapsed_seeds=(2,)), _arm(_four(0.80, shift=0.02))
    )
    assert got == "PAYS"
    assert measure["mean_effect"] > outcome.WARMUP_MATERIAL_EFFECT


def test_the_warmup_costs_when_the_score_falls_beyond_half_a_seed_width() -> None:
    """Must be reachable. A criterion that cannot return COSTS is not judging the trade-off."""
    got, reasons, _ = outcome.warmup_verdict(
        _arm(_four(0.80), collapsed_seeds=(2,)), _arm(_four(0.80, shift=-0.02))
    )
    assert got == "COSTS"
    assert any("trade-off" in r for r in reasons)


def test_a_warmup_that_does_not_reduce_the_collapse_is_ineffective() -> None:
    """Whatever the score did. The warmup was added to stop early collapse; if the cells still
    fail, a score change is not attributable to it."""
    got, reasons, _ = outcome.warmup_verdict(
        _arm(_four(0.80)), _arm(_four(0.80, shift=0.05), collapsed_seeds=(0, 1, 2))
    )
    assert got == "INEFFECTIVE"
    assert any("did not reduce the collapse" in r for r in reasons)


def test_the_effect_is_standardised_so_endpoint_scales_do_not_dominate() -> None:
    """The reason the new criterion divides by each endpoint's own seed noise.

    Two endpoints move by the SAME number of seed-widths, but one is scored on a ten-times
    wider scale. Averaging raw differences would let that one carry the whole result; the
    standardised mean must land on the shared per-endpoint effect instead.
    """
    before = _arm(
        {
            "ames": [0.80, 0.81, 0.82, 0.83, 0.84],
            "clearance_hepatocyte_az": [3.0, 3.1, 3.2, 3.3, 3.4],
        }
    )
    after = _arm(
        {
            "ames": [0.81, 0.82, 0.83, 0.84, 0.85],
            "clearance_hepatocyte_az": [3.1, 3.2, 3.3, 3.4, 3.5],
        }
    )
    effects = outcome.standardised_gains(before, after)
    assert effects["clearance_hepatocyte_az"]["raw_gain"] == pytest.approx(0.10, abs=1e-9)
    assert effects["ames"]["raw_gain"] == pytest.approx(0.01, abs=1e-9)
    # Ten times the raw gain, ten times the seed noise: the same standardised effect.
    assert effects["ames"]["effect"] == pytest.approx(
        effects["clearance_hepatocyte_az"]["effect"], rel=1e-6
    )


def test_the_script_states_what_the_gnn_lstm_sweep_cannot_answer() -> None:
    """Pre-registered scope. gnn_lstm fuses two branches that both lose to the DNN on 22/22, so
    it cannot settle whether fusion beats the baseline -- only fusion_all can. A sweep whose
    boundary is not written down gets read as settling more than it can."""
    doc = outcome.__doc__ or ""
    assert "fusion_all" in doc
    assert "DOES NOT" in doc


def test_the_standardised_correction_has_no_determinable_direction() -> None:
    """Pins a numeric claim in docs/23-MODEL-RESULTS.md that was asserted twice and wrong twice.

    First it said the standardised correction "runs in the direction that makes a confirmation
    easier to reach". Computed, it does not. Then it said the correction is "marginally stricter",
    which over-claims in the same way: that holds only under EQUAL raw gain on every endpoint, and
    the real gains will not be equal.

    This pins the honest version -- the direction is NOT DETERMINABLE in advance -- by asserting
    both halves of why:

      * standardising is MORE PERMISSIVE on at least one endpoint (low seed noise), so a result
        concentrated there passes standardised and fails raw;
      * and STRICTER on a majority (high seed noise), so a spread-out result does the opposite.

    Both being true at once is exactly what makes the direction depend on data that has not
    arrived. That unknowability, not a claimed direction, is why the threshold is left alone.

    Skipped rather than failed where the record is absent, so a fresh clone without results does
    not fail CI on a claim about data it does not have.
    """
    record = Path(__file__).resolve().parents[1] / "results/ablation_gnn_lstm_pregate.parquet"
    if not record.is_file():
        pytest.skip("pre-fix record not present")

    frame = pd.read_parquet(record)
    sds = {
        str(name): float(group["test_score"].std(ddof=1))
        for name, group in frame.groupby("dataset")
    }
    assert len(sds) == 6, f"expected the 6 overlapping endpoints, got {sorted(sds)}"

    # The raw-equivalent of a 0.5 sd threshold, endpoint by endpoint.
    equivalent = {name: outcome.WARMUP_MATERIAL_EFFECT * sd for name, sd in sds.items()}
    stricter = [n for n, eq in equivalent.items() if eq > outcome.CONFIRM_MIN_GAIN]
    permissive = [n for n, eq in equivalent.items() if eq < outcome.CONFIRM_MIN_GAIN]

    # BOTH directions are present. This is the whole claim: neither is "the" direction.
    assert stricter, "no endpoint is stricter under standardisation"
    assert permissive, "no endpoint is more permissive under standardisation"
    assert len(stricter) == 4, f"expected 4 stricter, got {sorted(stricter)}"
    assert sorted(permissive) == ["ames", "bbb_martins"], sorted(permissive)

    # And the uniform-gain case, which is the only one that yields a single number, is a near tie
    # -- so even the averaged comparison does not establish a direction worth acting on.
    fires_standardised = 0.5 / statistics.mean(1.0 / sd for sd in sds.values())
    assert fires_standardised == pytest.approx(0.0206, abs=0.0005)
    assert abs(fires_standardised - outcome.CONFIRM_MIN_GAIN) < 0.002, (
        "a near tie under uniform gain; a confident direction should not be read from it"
    )


def test_the_tuning_endpoint_is_excluded_from_the_primary_figure() -> None:
    """The gate was built, probed and calibrated against caco2_wang over three days, then
    returned +1.47 sd there against +0.16 sd across the five endpoints it was not built against.

    A nine-fold concentration on the development endpoint is the signature of fitting to it, and
    excluding it is what makes the remaining number a measurement rather than a restatement of the
    tuning. So the primary figure holds it out; including it is the sensitivity check.
    """
    assert outcome.TUNING_ENDPOINT == "caco2_wang"

    before = _arm(
        {
            "caco2_wang": [0.40, 0.41, 0.42, 0.43, 0.44],
            "ames": [0.80, 0.81, 0.82, 0.83, 0.84],
            "bbb_martins": [0.84, 0.85, 0.86, 0.87, 0.88],
        }
    )
    # A large move on the tuning endpoint only; the other two are flat.
    after = _arm(
        {
            "caco2_wang": [0.30, 0.31, 0.32, 0.33, 0.34],
            "ames": [0.80, 0.81, 0.82, 0.83, 0.84],
            "bbb_martins": [0.84, 0.85, 0.86, 0.87, 0.88],
        }
    )
    primary = outcome.primary_effect(before, after)

    assert primary["excluded"] == "caco2_wang"
    assert primary["endpoints"] == ["ames", "bbb_martins"]
    assert primary["n"] == 2
    # The held-out endpoints did not move, so the primary figure must not.
    assert primary["mean_effect"] == pytest.approx(0.0, abs=1e-9)
    # While the tuning endpoint moved a great deal. Reported, for contrast, never averaged in.
    assert primary["tuning_effect"] > 2.0


def test_the_primary_figure_survives_the_tuning_endpoint_being_absent() -> None:
    """Not every comparison includes caco2_wang -- the 8-endpoint sweep's other configurations
    will not always. Excluding a name that is not there must be a no-op, not a crash."""
    scores = {"ames": [0.80, 0.81, 0.82, 0.83, 0.84]}
    primary = outcome.primary_effect(_arm(scores), _arm(scores))
    assert primary["excluded"] is None
    assert primary["endpoints"] == ["ames"]
