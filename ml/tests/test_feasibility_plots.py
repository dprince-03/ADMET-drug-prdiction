"""The feasibility figures are drawn by the command, and a zero-byte figure counts as missing.

CLAUDE.md §7: a unit test that calls a plotting function proves the function works in isolation
and says nothing about whether anything calls it. The gate heatmap in this repository rendered
happily while plotting six statistics per branch as six extra branches, and `eval/report.py`
imported fine while its table had never regenerated. So these tests drive
`admet feasibility plots` as a subprocess over fixture records and assert the files it promised
exist and are non-trivial.

§7b: matplotlib creates a file before writing to it, so "the command exited 0" and "a figure was
drawn" are different claims. The size assertions are the second one.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

#: Smaller than any real PNG this produces; large enough that an empty or header-only file fails.
MIN_FIGURE_BYTES = 2000

FIGURES = (
    "feasibility_training.png",
    "feasibility_topk.png",
    "feasibility_beam_fix.png",
    "feasibility_verdict.png",
)


@pytest.fixture
def records(tmp_path: Path) -> dict[str, Path]:
    """A complete, minimal set of the records the figures read."""
    metrics = tmp_path / "metrics.csv"
    pd.DataFrame(
        {
            "epoch": [0, 0, 1, 1, 2, 2],
            "step": [10, 10, 20, 20, 30, 30],
            "train/loss": [3.0, None, 2.0, None, 1.5, None],
            "train/token_acc": [0.2, None, 0.5, None, 0.7, None],
            "val/loss": [None, 2.8, None, 1.9, None, 1.4],
            "val/token_acc": [None, 0.25, None, 0.55, None, 0.75],
        }
    ).to_csv(metrics, index=False)

    card = tmp_path / "card.json"
    card.write_text(json.dumps({"best_epoch": 1, "best_val_loss": 1.9}), encoding="utf-8")

    results = tmp_path / "topk.parquet"
    pd.DataFrame(
        [
            {
                "label": "canonical",
                "top_1": 0.30,
                "top_3": 0.46,
                "top_5": 0.53,
                "top_10": 0.60,
                "invalid_rate": 0.09,
                "n_examples": 100,
                "verdict_feasible": 0,
                "verdict_one_step_short": 95,
                "verdict_unknown": 5,
            },
            {
                "label": "canonical_catalogued",
                "top_1": 0.30,
                "top_3": 0.46,
                "top_5": 0.53,
                "top_10": 0.60,
                "invalid_rate": 0.09,
                "n_examples": 100,
                "verdict_feasible": 2,
                "verdict_one_step_short": 93,
                "verdict_unknown": 5,
            },
        ]
    ).to_parquet(results)

    baselines = tmp_path / "baselines.json"
    baselines.write_text(
        json.dumps(
            {
                "class_unknown": {
                    "_comment": "ignored",
                    "retrosim (Coley et al. 2017)": {
                        "top_1": 37.3,
                        "top_3": 54.7,
                        "top_5": 63.3,
                        "top_10": 74.1,
                    },
                    "transformer (Karpov et al. 2019)": {
                        "top_1": 37.9,
                        "top_3": 57.3,
                        "top_5": 62.7,
                        "top_10": None,
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    audit = tmp_path / "audit.json"
    audit.write_text(
        json.dumps(
            {
                "n": 800,
                "residual_cases": 108,
                "residual_with_multi_in_beam": 104,
                "residual_with_multi_in_beam_rate": 0.963,
                "residual_gold_anywhere_in_beam": 31,
                "residual_gold_in_beam_rate": 0.287,
            }
        ),
        encoding="utf-8",
    )

    ceiling = tmp_path / "ceiling.json"
    ceiling.write_text(
        json.dumps(
            {
                "ground_truth_feasible_rate": 0.0,
                "fragment_rate": 0.0018,
                "sets_wholly_catalogued": 0,
                "n_reactions": 2000,
                "fragments_catalogued": 6,
                "n_fragments": 3415,
            }
        ),
        encoding="utf-8",
    )

    return {
        "metrics": metrics,
        "card": card,
        "results": results,
        "baselines": baselines,
        "audit": audit,
        "ceiling": ceiling,
        "out": tmp_path / "figures",
    }


def _run(records: dict[str, Path], *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "admet.cli",
            "feasibility",
            "plots",
            "--metrics",
            str(records["metrics"]),
            "--card",
            str(records["card"]),
            "--results",
            str(records["results"]),
            "--baselines",
            str(records["baselines"]),
            "--audit",
            str(records["audit"]),
            "--ceiling",
            str(records["ceiling"]),
            "--out",
            str(records["out"]),
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_command_draws_every_figure_and_none_is_trivial(records: dict[str, Path]) -> None:
    """The must-pass case, and the one §7 is about: the command, not the functions."""
    result = _run(records)

    assert result.returncode == 0, result.stderr
    for name in FIGURES:
        figure = records["out"] / name
        assert figure.is_file(), f"{name} was not drawn\n{result.stderr}"
        assert figure.stat().st_size > MIN_FIGURE_BYTES, (
            f"{name} is {figure.stat().st_size} bytes -- matplotlib creates a file before "
            "writing it, so this is what a failed draw looks like"
        )


def test_a_missing_record_fails_the_command_rather_than_drawing_three(
    records: dict[str, Path],
) -> None:
    """A plotting run that quietly draws fewer figures than asked is the third zero-work success."""
    records["audit"].unlink()

    result = _run(records)

    assert result.returncode == 1
    assert "beam" in result.stderr.lower()
    assert not (records["out"] / "feasibility_beam_fix.png").exists()


def test_allow_missing_is_the_explicit_escape_and_still_draws_the_rest(
    records: dict[str, Path],
) -> None:
    """Accepting a gap must be a decision someone took, not the default."""
    records["ceiling"].unlink()

    result = _run(records, "--allow-missing")

    assert result.returncode == 0, result.stderr
    assert (records["out"] / "feasibility_topk.png").is_file()
    assert not (records["out"] / "feasibility_verdict.png").exists()


def test_an_empty_record_tree_fails_rather_than_reading_production(tmp_path: Path) -> None:
    """§7c: a test for a gate must fail when pointed at an empty tree.

    If this passes, the command is falling back to the repository's real `results/` directory and
    every other test here is reading production rather than its fixtures.
    """
    empty = {
        key: tmp_path / f"absent_{key}"
        for key in ("metrics", "card", "results", "baselines", "audit", "ceiling")
    }
    empty["out"] = tmp_path / "figures"

    result = _run(empty)

    assert result.returncode == 1
    assert not list(empty["out"].glob("*.png")) if empty["out"].exists() else True


def test_the_topk_figure_names_our_row_rather_than_a_hardcoded_number(
    records: dict[str, Path],
) -> None:
    """R-6: a figure is regenerated from a record, never from a number typed into the plot code.

    Pointing the command at a result row that does not exist must fail, which it cannot do if the
    figure is drawing a constant.
    """
    pd.DataFrame(
        [
            {
                "label": "something_else",
                "top_1": 0.1,
                "top_3": 0.2,
                "top_5": 0.3,
                "top_10": 0.4,
                "verdict_feasible": 0,
                "verdict_one_step_short": 1,
                "verdict_unknown": 0,
            }
        ]
    ).to_parquet(records["results"])

    result = _run(records)

    assert result.returncode == 1
    assert "canonical" in result.stderr
