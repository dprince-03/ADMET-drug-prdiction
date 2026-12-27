"""The head-to-head table generator behind 23-MODEL-RESULTS' headline.

The table it writes is the project's main claim, so the ways it could be quietly wrong matter:
reading MAE as though more were better, counting an endpoint one configuration has not finished,
or writing a file that looks regenerated and is not. Driven through `main` and off disk, not by
importing `markdown` and checking a string (CLAUDE.md section 7).
"""

from __future__ import annotations

import importlib.util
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


h2h = _load("head_to_head")


def _record(
    directory: Path,
    model: str,
    *,
    metric: str,
    score: float,
    seeds: int = 5,
    dataset: str = "caco2_wang",
    regime: str = "scratch",
) -> None:
    pd.DataFrame(
        {
            "dataset": [dataset] * seeds,
            "seed": list(range(seeds)),
            "model": [model] * seeds,
            "regime": [regime] * seeds,
            "metric": [metric] * seeds,
            "test_score": [score + 0.001 * i for i in range(seeds)],
        }
    ).to_parquet(directory / f"ablation_{model}_{regime}.parquet", index=False)


def test_a_lower_mae_wins(tmp_path: Path) -> None:
    """Direction-awareness. Reading MAE as "higher is better" inverts the whole table."""
    _record(tmp_path, "dnn", metric="mae", score=0.32)
    _record(tmp_path, "gnn", metric="mae", score=0.40)

    out = tmp_path / "table.md"
    assert h2h.main(["--results", str(tmp_path), "--models", "gnn", "dnn", "--out", str(out)]) == 0

    body = out.read_text()
    assert "| dnn |" in body
    assert "**dnn 1**" in body and "**gnn 0**" in body


def test_a_higher_auroc_wins(tmp_path: Path) -> None:
    _record(tmp_path, "dnn", metric="roc-auc", score=0.82)
    _record(tmp_path, "gnn", metric="roc-auc", score=0.79)

    assert h2h.main(["--results", str(tmp_path), "--models", "gnn", "dnn"]) == 0


def test_an_endpoint_one_configuration_has_not_finished_is_excluded(tmp_path: Path) -> None:
    """Three seeds is not a result, and must not be compared against five."""
    _record(tmp_path, "dnn", metric="mae", score=0.32)
    _record(tmp_path, "gnn", metric="mae", score=0.40, seeds=3)

    out = tmp_path / "table.md"
    assert h2h.main(["--results", str(tmp_path), "--models", "gnn", "dnn", "--out", str(out)]) == 1
    assert not out.exists(), "an excluded-everything run must not leave a table behind"


def test_a_second_endpoint_still_counts_when_a_first_is_incomplete(tmp_path: Path) -> None:
    for model, score in (("dnn", 0.32), ("gnn", 0.40)):
        frames = [
            pd.DataFrame(
                {
                    "dataset": ["caco2_wang"] * 5,
                    "seed": list(range(5)),
                    "model": [model] * 5,
                    "regime": ["scratch"] * 5,
                    "metric": ["mae"] * 5,
                    "test_score": [score] * 5,
                }
            ),
            pd.DataFrame(
                {
                    "dataset": ["ames"] * (5 if model == "dnn" else 2),
                    "seed": list(range(5 if model == "dnn" else 2)),
                    "model": [model] * (5 if model == "dnn" else 2),
                    "regime": ["scratch"] * (5 if model == "dnn" else 2),
                    "metric": ["roc-auc"] * (5 if model == "dnn" else 2),
                    "test_score": [0.8] * (5 if model == "dnn" else 2),
                }
            ),
        ]
        pd.concat(frames).to_parquet(tmp_path / f"ablation_{model}_scratch.parquet", index=False)

    out = tmp_path / "table.md"
    assert h2h.main(["--results", str(tmp_path), "--models", "gnn", "dnn", "--out", str(out)]) == 0
    body = out.read_text()
    assert "caco2_wang" in body
    assert "ames" not in body, "ames has 2 gnn seeds and must be excluded, not compared"
    assert "1 endpoints complete" in body


def test_a_missing_configuration_fails_rather_than_reporting_the_rest(tmp_path: Path) -> None:
    """Silently dropping `lstm` would publish a two-way table captioned as three-way."""
    _record(tmp_path, "dnn", metric="mae", score=0.32)
    _record(tmp_path, "gnn", metric="mae", score=0.40)

    assert h2h.main(["--results", str(tmp_path), "--models", "gnn", "dnn", "lstm"]) == 1


def test_the_written_file_says_it_is_generated(tmp_path: Path) -> None:
    """R-6: a reader must be able to tell the table is not hand-maintained."""
    _record(tmp_path, "dnn", metric="mae", score=0.32)
    _record(tmp_path, "gnn", metric="mae", score=0.40)
    out = tmp_path / "table.md"

    h2h.main(["--results", str(tmp_path), "--models", "gnn", "dnn", "--out", str(out)])

    assert out.stat().st_size > 0
    assert "generated by scripts/head_to_head.py" in out.read_text()


def test_a_regime_is_not_mixed_into_the_comparison(tmp_path: Path) -> None:
    """`pregate` and `prewarmup` rows share a model name with `scratch` ones by design."""
    _record(tmp_path, "dnn", metric="mae", score=0.32)
    _record(tmp_path, "gnn", metric="mae", score=0.40)
    _record(tmp_path, "gnn", metric="mae", score=0.10, regime="pregate")

    out = tmp_path / "table.md"
    assert h2h.main(["--results", str(tmp_path), "--models", "gnn", "dnn", "--out", str(out)]) == 0
    body = out.read_text()
    assert "0.1" not in body, "a pregate score must not win a scratch comparison"
    assert "| dnn |" in body


def test_the_committed_table_matches_the_committed_record() -> None:
    """The shipped file is regenerable from the record, not a stale paste.

    This is the check that `eval/report.py` lacked when its comparison table went stale.
    """
    root = Path(__file__).resolve().parents[2]
    shipped = root / "docs" / "_generated" / "wave1_head_to_head.md"
    results = Path(__file__).resolve().parents[1] / "results"
    if not shipped.exists() or not sorted(results.glob("ablation_*.parquet")):
        pytest.skip("no committed table or record in this checkout")

    import io
    from contextlib import redirect_stdout

    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = h2h.main(["--results", str(results), "--models", "gnn", "dnn", "lstm"])

    assert code == 0
    assert buffer.getvalue().strip() == shipped.read_text().strip(), (
        "docs/_generated/wave1_head_to_head.md is stale; regenerate it with scripts/head_to_head.py"
    )
