"""The 22-endpoint benchmark table generator (R-6).

The failures that matter here are a partial sweep leaking in as "our best config", and a gap
narrower than our own noise being reported as a win.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
import yaml

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "benchmark_table.py"
_REAL_PUBLISHED = Path(__file__).resolve().parents[1] / "configs" / "minimol_table2.yaml"

ENDPOINTS = [("caco2_wang", "mae", 0.30), ("ames", "roc-auc", 0.85), ("dili", "roc-auc", 0.90)]


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    results = tmp_path / "results"
    results.mkdir()
    published = {
        "retrieved": "2026-12-25",
        "source": "test",
        "table": "2",
        "benchmarks": {
            name: {
                "metric": metric,
                "size": 500,
                "sota_jan2024": ref,
                "sota_std": 0.01,
                "mole": ref,
                "mole_std": 0.01,
                "minimol": ref,
                "minimol_std": 0.01,
                "rank": 1,
            }
            for name, metric, ref in ENDPOINTS
        },
    }
    (tmp_path / "published.yaml").write_text(yaml.safe_dump(published))
    return tmp_path


def _write(tree: Path, model: str, *, shift: float, only: list[str] | None = None) -> None:
    rows = []
    for name, metric, base in ENDPOINTS:
        if only is not None and name not in only:
            continue
        sign = -1 if metric == "mae" else 1
        for seed, off in enumerate([-0.002, -0.001, 0.0, 0.001, 0.002]):
            rows.append(
                {
                    "dataset": name,
                    "seed": seed,
                    "metric": metric,
                    "test_score": base + sign * shift + off,
                    "model": model,
                    "n_train": 100,
                    "n_test": 50,
                }
            )
    pd.DataFrame(rows).to_parquet(tree / "results" / f"ablation_{model}.parquet")


def _run(tree: Path, *extra: str) -> tuple[int, str]:
    done = subprocess.run(
        [
            sys.executable,
            str(_SCRIPT),
            "--results",
            str(tree / "results"),
            "--published",
            str(tree / "published.yaml"),
            "--out",
            str(tree / "out.md"),
            *extra,
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    return done.returncode, done.stdout + done.stderr


def test_check_only_writes_nothing(tree: Path) -> None:
    _write(tree, "dnn", shift=0.0)
    code, text = _run(tree, "--models", "dnn", "--check-only")
    assert code == 0, text
    assert not (tree / "out.md").exists()
    assert "nothing written" in text


def test_a_partial_configuration_is_not_eligible(tree: Path) -> None:
    """THE LEAK THIS EXISTS FOR. On 2026-12-27 fusion_all, 6 endpoints into a sweep of 8 and
    failing the gate-health guard on four of them, was selected as "our best config" on one
    endpoint of the benchmark table. A partial config's best endpoints are its luckiest."""
    _write(tree, "dnn", shift=0.0)
    _write(tree, "fusion_all", shift=0.20, only=["dili"])  # spectacular, and on one endpoint
    code, text = _run(tree, "--models", "dnn", "fusion_all")
    assert code == 0, text
    assert "not eligible" in text
    assert "fusion_all" in text
    assert "fusion_all" not in (tree / "out.md").read_text()


def test_no_eligible_configuration_is_an_error_not_an_empty_table(tree: Path) -> None:
    _write(tree, "fusion_all", shift=0.2, only=["dili"])
    code, text = _run(tree, "--models", "fusion_all")
    assert code == 1, text
    assert "no configuration is complete" in text


def test_a_gap_inside_our_own_spread_is_a_tie_not_a_win(tree: Path) -> None:
    """Calling a difference narrower than our own cross-seed noise a win is the error the tie
    column exists to prevent. Reinforced 2026-12-27: a gap around 0.02 is not evidence of
    anything, since the same config re-run at the same seed moved by that much."""
    _write(tree, "dnn", shift=0.0005)
    code, text = _run(tree, "--models", "dnn")
    assert code == 0, text
    body = (tree / "out.md").read_text()
    assert "beats 0, ties 3, loses 0" in body, body[:1200]


def test_a_real_gain_beyond_the_spread_is_a_win(tree: Path) -> None:
    _write(tree, "dnn", shift=0.05)
    code, _ = _run(tree, "--models", "dnn")
    assert code == 0
    assert "beats 3, ties 0, loses 0" in (tree / "out.md").read_text()


def test_mae_direction_is_respected(tree: Path) -> None:
    """Lower MAE is better. A naive subtraction scores an improvement as a loss.

    0.300 -> 0.250 MAE is a 0.050 IMPROVEMENT, so the row must show a positive gap, not -0.050.
    """
    _write(tree, "dnn", shift=0.05)
    _run(tree, "--models", "dnn")
    body = (tree / "out.md").read_text()
    row = next(line for line in body.splitlines() if "caco2_wang" in line)
    assert "+0.050" in row, row
    assert "-0.050" not in row, row


def test_the_real_table_regenerates_over_all_22(tmp_path: Path) -> None:
    """R-6: the committed table is reproducible from the records by this script."""
    out = tmp_path / "benchmark_22.md"
    done = subprocess.run(
        [sys.executable, str(_SCRIPT), "--out", str(out)],
        capture_output=True,
        text=True,
        timeout=600,
        cwd=_SCRIPT.parent.parent,
    )
    if "no configuration is complete" in done.stdout + done.stderr:
        pytest.skip("no complete configuration in this tree")
    assert done.returncode == 0, done.stdout + done.stderr
    body = out.read_text()
    published = yaml.safe_load(_REAL_PUBLISHED.read_text())["benchmarks"]
    for name in published:
        assert f"`{name}`" in body, name
    assert "do not edit by hand" in body
    assert "0 pending" in body, "the real tree should have every endpoint scored"
    # The three comparisons must be stated separately, never collapsed into one headline --
    # B is mostly a reproduction check wearing a comparison's clothes, and saying so is the point.
    for marker in (
        # A is a DECLARED MISMATCH, not a reproduction -- decided 2026-12-28. Matching the paper's
        # protocol has to be all three divergences or none, because fixing only the largest
        # (ensembling) leaves a tuned-vs-untuned comparison that LOOKS matched. None-with-disclosure
        # was chosen, so the label is load-bearing: without it the 12 losses read as our defect.
        "single untuned model",
        "tuned 5-fold ensemble",
        "all three or none",
        "None-with-disclosure",  # the phrase wraps in the generated file; match the unwrapped part
        "A mixture.",
        "SOTA Jan-2024",
        "B is not a statement about the field",
    ):
        assert marker in body, marker
    assert "**Reproduction.**" not in body, (
        "comparison A must NOT be labelled a reproduction: the paper's figures are a tuned 5-fold "
        "ensemble and ours is a single untuned model, which is a declared protocol mismatch"
    )
    # And the provenance tiers must name the live pages as NOT the source.
    assert "never**" in body or "**never**" in body, "the page/paper distinction must be stated"
