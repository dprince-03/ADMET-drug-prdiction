"""The pre-registered stopping condition for the fusion track.

This script decides whether `ml/` is done, so the failure that matters is a criterion that cannot
return STOP -- or one that returns a decision from two endpoints. Driven as a subprocess over
fixture records, because a decision procedure that cannot be pointed at fixtures cannot be tested
(CLAUDE.md 7a).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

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


def _frame(model: str, *, shift: float, only: list[str] | None = None) -> pd.DataFrame:
    rows = []
    for name, metric, base in EIGHT:
        if only is not None and name not in only:
            continue
        sign = -1 if metric == "mae" else 1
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


def _write_fusion(tree: Path, *, shift: float, only: list[str] | None = None) -> None:
    _frame("fusion_all", shift=shift, only=only).to_parquet(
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


def test_the_consistency_route_cannot_rescue_this_run() -> None:
    """THE LEGITIMACY TEST for adding a pass route while the sweep is running.

    Adding a new way to CONTINUE mid-sweep is normally the exact move pre-registration forbids.
    It is admissible here only because it is already arithmetically unreachable: `dili` is
    complete at 5 seeds and NEGATIVE, every consistency route requires EVERY held-out endpoint to
    be positive, so the route cannot fire for this run whatever else arrives. It can make a future
    verdict stricter; it cannot flip this STOP to CONTINUE.

    Asserted against the committed record rather than a fixture, because the claim is about this
    run specifically. Skipped if the record is absent.
    """
    import importlib.util

    record = Path(__file__).resolve().parents[1] / "results/ablation_fusion_all_scratch.parquet"
    baseline_path = Path(__file__).resolve().parents[1] / "results/ablation.parquet"
    if not record.is_file() or not baseline_path.is_file():
        pytest.skip("records not present")

    spec = importlib.util.spec_from_file_location("fusion_verdict", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["fusion_verdict"] = module
    spec.loader.exec_module(module)

    fusion = pd.read_parquet(record)
    if "dili" not in set(fusion["dataset"]):
        pytest.skip("dili has not landed yet")
    baseline_all = pd.read_parquet(baseline_path)
    baseline = baseline_all[baseline_all["model"] == "dnn"]

    names = module.selection(
        Path(__file__).resolve().parents[1] / "configs/sweep/architecture_8.yaml"
    )
    _, _, measurements = module.verdict(fusion, baseline, names)

    assert measurements["rows"]["dili"]["effect"] < 0, "dili is the reason the route is unreachable"
    assert measurements["all_positive"] is False
    assert "dili" in measurements["harmful"]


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
