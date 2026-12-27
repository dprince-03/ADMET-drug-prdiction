"""The pre-registered stopping condition for the fusion track.

This script decides whether `ml/` is done, so the failure that matters is a criterion that cannot
return STOP -- or one that returns a decision from two endpoints. Driven as a subprocess over
fixture records, because a decision procedure that cannot be pointed at fixtures cannot be tested
(CLAUDE.md 7a).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import yaml

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "fusion_verdict.py"

EIGHT = [
    ("dili", "roc-auc", 0.80),
    ("half_life_obach", "spearman", 0.30),
    ("cyp2c9_substrate_carbonmangels", "pr-auc", 0.40),
    ("caco2_wang", "mae", 0.40),
    ("clearance_microsome_az", "spearman", 0.46),
    ("lipophilicity_astrazeneca", "mae", 0.60),
    ("ames", "roc-auc", 0.82),
    ("cyp2c9_veith", "pr-auc", 0.75),
]
OFFSETS = [-0.03, -0.01, 0.0, 0.01, 0.03]


PATHS = ("gnn", "lstm", "cnn", "descriptors")


# Three distinct gate states, because the verdict now treats them differently and conflating them
# is the mistake it was changed to stop making.
#   "routing"     wide spread, little shutting -- the guard passes it.
#   "held"        every quantile exactly 0.5 -- the warmup hold. NOT gated fusion; the run is
#                 DROPPED, because an equal-weight fusion is a different model.
#   "mostly_shut" wide spread but the branch is off for most molecules -- the guard FAILS it, and
#                 it is the gate working. Reported, not withheld.
def _gates(state: str = "routing") -> str:
    body: dict[str, float] = {}
    for path in PATHS:
        if state == "held":
            p10, p50, p90, shut, opened = 0.5, 0.5, 0.5, 0.0, 0.0
        elif state == "mostly_shut":
            p10, p50, p90, shut, opened = 0.02, 0.10, 0.44, 0.51, 0.01
        else:
            p10, p50, p90, shut, opened = 0.1, 0.5, 0.9, 0.05, 0.05
        body[f"gate_{path}"] = 0.5
        body[f"gate_{path}_p10"] = p10
        body[f"gate_{path}_p50"] = p50
        body[f"gate_{path}_p90"] = p90
        body[f"gate_{path}_frac_shut"] = shut
        body[f"gate_{path}_frac_open"] = opened
        body[f"gate_{path}_saturation"] = 0.1
        body[f"global_gate_{path}"] = 0.6
    return json.dumps(body)


def _frame(
    model: str,
    *,
    shift: float,
    only: list[str] | None = None,
    state: str = "routing",
    states: dict[str, str] | None = None,
    best_epoch: int = 20,
) -> pd.DataFrame:
    rows = []
    for name, metric, base in EIGHT:
        if only is not None and name not in only:
            continue
        sign = -1 if metric == "mae" else 1
        ok = (states or {}).get(name, state)
        for seed, offset in enumerate(OFFSETS):
            rows.append(
                {
                    "dataset": name,
                    "seed": seed,
                    "metric": metric,
                    "test_score": base + sign * shift + offset,
                    "model": model,
                    "n_train": 1000,
                    "n_test": 200,
                    "gates": _gates(ok),
                    "best_epoch": 2 if ok == "held" else best_epoch,
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    results = tmp_path / "results"
    results.mkdir()
    selection = tmp_path / "architecture_8.yaml"
    selection.write_text(yaml.safe_dump({"endpoints": [n for n, _, _ in EIGHT]}))
    _frame("dnn", shift=0.0).to_parquet(results / "ablation.parquet")
    return tmp_path


def _run(tree: Path) -> tuple[int, str]:
    done = subprocess.run(
        [
            sys.executable,
            str(_SCRIPT),
            "--results-dir",
            str(tree / "results"),
            "--selection",
            str(tree / "architecture_8.yaml"),
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    return done.returncode, done.stdout + done.stderr


def _write_fusion(
    tree: Path, *, shift: float, only: list[str] | None = None, state: str = "routing"
) -> None:
    _frame("fusion_all", shift=shift, only=only, state=state).to_parquet(
        tree / "results" / "ablation_fusion_all_scratch.parquet"
    )


def test_a_material_gain_says_continue(tree: Path) -> None:
    """0.03 against a pooled sd of ~0.022 is comfortably over half a seed-width."""
    _write_fusion(tree, shift=0.03)
    code, text = _run(tree)
    assert code == 0, text
    assert "FUSION PAYS" in text


def test_no_gain_says_stop(tree: Path) -> None:
    """Must be reachable, or the criterion is not a criterion."""
    _write_fusion(tree, shift=0.0)
    code, text = _run(tree)
    assert code == 5, text
    assert "FUSION DOES NOT PAY" in text
    assert "negative result" in text


def test_a_stop_routes_to_the_benchmark_table_not_to_serving(tree: Path) -> None:
    """CORRECTED 2026-12-27. A stop retires fusion and settles the ARCHITECTURE question. It does
    not declare ml/ done: the 22-endpoint benchmark table for the winning configuration is still
    owed, and it is the only thing supporting a claim against published TDC numbers rather than
    against our own DNN. The earlier wording routed a stop straight to the serving layer."""
    _write_fusion(tree, shift=0.0)
    _, text = _run(tree)
    assert "BENCHMARK TABLE" in text
    assert "ml/ is not done until that table is generated" in text
    assert "serving layer" not in text, "a stop must not route to serving"


def test_a_loss_says_stop(tree: Path) -> None:
    _write_fusion(tree, shift=-0.02)
    code, text = _run(tree)
    assert code == 5, text
    assert "FUSION DOES NOT PAY" in text


def test_the_tempting_band_resolves_to_stop(tree: Path) -> None:
    """THE CASE THIS EXISTS FOR. A small positive effect -- direction right, magnitude
    immaterial -- is the outcome that always argues for one more configuration. It is
    pre-registered as a stop, and the reason is printed so the decision is not re-litigated."""
    _write_fusion(tree, shift=0.005)
    code, text = _run(tree)
    assert code == 5, text
    assert "immaterial" in text
    assert "PRE-REGISTERED as a stop" in text


def test_two_endpoints_cannot_decide(tree: Path) -> None:
    """A verdict from 2 of 7 is the single-endpoint probe mistake again."""
    _write_fusion(tree, shift=0.03, only=["dili", "half_life_obach"])
    code, text = _run(tree)
    assert code == 3, text
    assert "INSUFFICIENT DATA" in text


def test_the_tuning_endpoint_is_never_averaged_in(tree: Path) -> None:
    """caco2_wang could carry the verdict on its own if included: the gate was built on it.
    A huge gain THERE and nothing anywhere else must still read as a stop."""
    frames = [_frame("fusion_all", shift=0.0, only=[n for n, _, _ in EIGHT if n != "caco2_wang"])]
    frames.append(_frame("fusion_all", shift=0.25, only=["caco2_wang"]))
    pd.concat(frames).to_parquet(tree / "results" / "ablation_fusion_all_scratch.parquet")
    code, text = _run(tree)
    assert code == 5, text
    assert "caco2_wang" in text
    assert "NOT averaged in" in text


def test_a_missing_fusion_record_is_insufficient_not_a_stop(tree: Path) -> None:
    """Before the sweep writes anything, "no record" must not read as "no gain" -- that would
    declare ml/ done on the strength of a file that does not exist yet."""
    code, text = _run(tree)
    assert code == 3, text
    assert "has not written a record yet" in text


def test_the_thresholds_are_the_ones_pre_registered() -> None:
    """Pinned so that loosening one to fit a result is a visible diff."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("fusion_verdict", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["fusion_verdict"] = module
    spec.loader.exec_module(module)
    assert module.MATERIAL_EFFECT == 0.5
    assert module.TUNING_ENDPOINT == "caco2_wang"
    assert module.MIN_ENDPOINTS_TO_DECIDE == 6
    assert module.SEEDS_REQUIRED == 5


# ── the consistency axis ────────────────────────────────────────────────────────
# This project's strongest result is a COUNT -- the DNN winning 22 of 22 -- not a mean, because
# consistency was the finding. A fusion winning every endpoint at +0.3 sd would be a real effect
# that a mean-only criterion discards: all-in-one-direction on 7 endpoints is p = 0.008.
def test_the_consistency_route_passes_a_small_but_universal_gain(tree: Path) -> None:
    """Below the magnitude bar, above the consistency bar, positive everywhere."""
    _write_fusion(tree, shift=0.008)
    code, text = _run(tree)
    assert code == 0, text
    assert "CONSISTENCY route" in text
    assert "positive on ALL" in text


def test_the_consistency_route_needs_all_positive_not_most(tree: Path) -> None:
    """Six of seven is not the claim. The inference comes from there being no exceptions."""
    others = [n for n, _, _ in EIGHT if n not in {"caco2_wang", "dili"}]
    frames = [_frame("fusion_all", shift=0.008, only=others)]
    frames.append(_frame("fusion_all", shift=-0.004, only=["dili"]))
    pd.concat(frames).to_parquet(tree / "results" / "ablation_fusion_all_scratch.parquet")
    code, text = _run(tree)
    assert code == 5, text
    assert "not all, so the consistency route is out" in text


def test_the_consistency_route_argument_was_withdrawn_and_the_sweep_yields_no_verdict() -> None:
    """WITHDRAWN 2026-12-27, the same day it was made.

    The consistency route was added after data had started arriving. The argument offered for
    that being admissible was: `dili` is complete and negative, every consistency route needs
    every held-out endpoint positive, therefore the route is already unreachable and can only
    make a future verdict stricter.

    THAT ARGUMENT IS VOID. dili's five runs fail the gate-health guard (10 of 20 cells), so its
    -1.50 sd is not a measurement of fusion and cannot be leaned on to bound anything. An
    unreachability claim resting on a withheld number is not a claim.

    What is true instead, and what this asserts: the health gate makes the question moot for this
    sweep. With four of five completed endpoints withheld, NO route can return a verdict here --
    not magnitude, not consistency. A relaunched sweep over a fixed gate is a fresh
    pre-registration where the consistency route is declared before any data, which is where it
    belongs. So the route stands for future sweeps and decides nothing about this one.
    """
    record = Path(__file__).resolve().parents[1] / "results/ablation_fusion_all_scratch.parquet"
    baseline_path = Path(__file__).resolve().parents[1] / "results/ablation.parquet"
    if not record.is_file() or not baseline_path.is_file():
        pytest.skip("records not present")
    fv = _load_fv()
    fusion = pd.read_parquet(record)
    if "dili" not in set(fusion["dataset"]):
        pytest.skip("dili has not landed yet")
    baseline_all = pd.read_parquet(baseline_path)
    baseline = baseline_all[baseline_all["model"] == "dnn"]
    names = fv.selection(
        Path(__file__).resolve().parents[1] / "configs/sweep/architecture_8.yaml"
    )
    outcome, _reasons, measurements = fv.verdict(fusion, baseline, names)

    # dili's gate failed the guard, so it is withheld and its sign bounds nothing.
    assert fv.gate_health(fusion, "dili")["healthy"] is False
    assert "dili" in measurements["unhealthy"]
    # And no route can decide this sweep either way.
    assert outcome not in {"FUSION PAYS", "FUSION DOES NOT PAY"}


def test_harm_is_tracked_separately_and_not_folded_into_the_mean(tree: Path) -> None:
    """Fusion being actively WORSE on an endpoint is a different statement from being useless
    there -- harmful rather than merely unhelpful -- and belongs in the write-up either way."""
    others = [n for n, _, _ in EIGHT if n not in {"caco2_wang", "dili"}]
    frames = [_frame("fusion_all", shift=0.0, only=others)]
    frames.append(_frame("fusion_all", shift=-0.05, only=["dili"]))
    pd.concat(frames).to_parquet(tree / "results" / "ablation_fusion_all_scratch.parquet")
    code, text = _run(tree)
    assert code == 5, text
    assert "HARM" in text
    assert "dili" in text
    assert "actively harmful" in text


def test_both_axes_are_reported_whatever_the_outcome(tree: Path) -> None:
    """Reported on every path, not only when one of them decides."""
    for shift in (0.03, 0.0, -0.02):
        _write_fusion(tree, shift=shift)
        _, text = _run(tree)
        assert "MAGNITUDE" in text, shift
        assert "CONSISTENCY" in text, shift
        assert "HARM" in text, shift


def test_the_consistency_thresholds_are_pinned() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("fusion_verdict", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["fusion_verdict"] = module
    spec.loader.exec_module(module)
    assert module.CONSISTENCY_MIN_MEAN == 0.25
    assert module.HARMFUL_EFFECT == -0.5


# ── the gate-health gate ────────────────────────────────────────────────────────
# The docstring promised from the start that "a DOES NOT PAY verdict over a broken run is a
# statement about the bug, not about fusion" -- and then computed the verdict anyway. These pin
# the caveat as enforced behaviour rather than prose.
def _load_fv() -> Any:
    import importlib.util

    spec = importlib.util.spec_from_file_location("fusion_verdict", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["fusion_verdict"] = module
    spec.loader.exec_module(module)
    return module


def test_gate_health_agrees_with_the_guard_on_the_real_record() -> None:
    """THE TEST THAT CAUGHT THE BUG. The first implementation read a 'spread' key the cell does
    not have, took the 0.0 default, and so reported every one of 20 cells failing for every
    endpoint -- including the one the guard passes. A health check stuck on FAIL looks
    conservative and silently withholds everything, so it is pinned against the guard's own count
    rather than against a hand-written expectation.
    """
    record = Path(__file__).resolve().parents[1] / "results/ablation_fusion_all_scratch.parquet"
    guard = Path(__file__).resolve().parents[1] / "scripts" / "check_gate_health.py"
    if not record.is_file():
        pytest.skip("record not present")
    fv = _load_fv()
    fusion = pd.read_parquet(record)

    checked = 0
    for name, group in fusion.groupby("dataset"):
        if len(group) < 5:
            continue
        done = subprocess.run(
            [sys.executable, str(guard), "--results", str(record), "--endpoint", str(name)],
            capture_output=True,
            text=True,
            timeout=300,
        )
        match = re.search(r"(\d+)/(\d+) cells failing", done.stdout + done.stderr)
        assert match, f"guard printed no count for {name}"
        mine = fv.gate_health(fusion, str(name))
        assert (mine["failing"], mine["cells"]) == (int(match.group(1)), int(match.group(2))), name
        checked += 1
    assert checked >= 1, "no endpoint had 5 seeds to check"


def test_runs_whose_gate_was_held_are_dropped_not_averaged(tree: Path) -> None:
    """A run whose gate never left the warmup hold is an equal-weight fusion, not gated fusion.
    Averaging it into a gated-fusion mean blends two different models."""
    _frame("fusion_all", shift=0.03, state="held").to_parquet(
        tree / "results" / "ablation_fusion_all_scratch.parquet"
    )
    code, text = _run(tree)
    assert code == 3, text
    assert "DROPPED as not gated fusion" in text
    assert "warmup hold" in text


def test_a_material_gain_from_held_runs_is_not_a_pass(tree: Path) -> None:
    """The dangerous direction: a big positive effect made entirely of runs that were not gated
    fusion must not report FUSION PAYS."""
    _frame("fusion_all", shift=0.05, state="held").to_parquet(
        tree / "results" / "ablation_fusion_all_scratch.parquet"
    )
    code, text = _run(tree)
    assert code != 0, text
    assert "FUSION PAYS" not in text


def test_the_guard_is_reported_but_no_longer_withholds(tree: Path) -> None:
    """NARROWED 2026-12-27. The guard used to veto an endpoint outright, which withheld 6 of 7.

    Its criteria require variable per-sample routing, so they fail a gate that routes clearly
    while shutting a branch for most molecules -- which is the gate working, and 27 of 160 real
    cells are in exactly that state. The driver was changed the same day to report the guard
    rather than obey it; the verdict obeying it was an inconsistency between two halves of one
    decision. A real gain over runs the guard dislikes must now still pass.
    """
    _frame("fusion_all", shift=0.03, state="mostly_shut").to_parquet(
        tree / "results" / "ablation_fusion_all_scratch.parquet"
    )
    code, text = _run(tree)
    assert "reported, not obeyed" in text or "guard FAIL" in text, text
    assert code == 0, f"the guard vetoed a real gain:\n{text}"
    assert "FUSION PAYS" in text


def test_a_healthy_gate_still_decides(tree: Path) -> None:
    """The health gate must not withhold everything -- it has to let a clean run through."""
    _write_fusion(tree, shift=0.03)
    code, text = _run(tree)
    assert code == 0, text
    assert "FUSION PAYS" in text


def test_the_routes_are_exactly_the_two_pre_registered() -> None:
    """THE LAST ROUND, pinned. Declared and committed 2026-12-27 before the re-run that produces
    the data: no fifth cycle, no new axis, no further criterion.

    A policy is not ordinarily testable, but this part of it is: there are exactly two routes to
    FUSION PAYS -- magnitude and consistency -- and exactly four outcomes. Adding a third route, or
    a fifth outcome, fails here. That is the mechanical half of "no new axis", and it fails loudly
    rather than drifting.
    """
    source = _SCRIPT.read_text(encoding="utf-8")
    pays_returns = source.count('"FUSION PAYS",')
    assert pays_returns == 2, (
        f"{pays_returns} routes to FUSION PAYS; exactly 2 were pre-registered "
        "(magnitude, consistency)"
    )
    assert "MAGNITUDE route" in source
    assert "CONSISTENCY route" in source

    fv = _load_fv()
    outcomes = {"FUSION PAYS", "FUSION DOES NOT PAY", "INSUFFICIENT DATA", "GATE UNHEALTHY"}
    exits = {
        fv.EXIT_PAYS,
        fv.EXIT_DOES_NOT_PAY,
        fv.EXIT_INSUFFICIENT,
        fv.EXIT_GATE_UNHEALTHY,
    }
    assert len(exits) == 4, "the four outcomes must have four distinct exit codes"
    for name in outcomes:
        assert f'"{name}"' in source, name
    assert "THIS IS THE LAST ROUND" in source, "the declaration must stay in the script"
