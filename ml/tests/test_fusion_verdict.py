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


def test_no_gain_says_stop_and_declare_ml_done(tree: Path) -> None:
    """Must be reachable, or the criterion is not a criterion."""
    _write_fusion(tree, shift=0.0)
    code, text = _run(tree)
    assert code == 5, text
    assert "FUSION DOES NOT PAY" in text
    assert "negative result" in text
    assert "ml/ done" in text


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
