"""The merged record must not claim one run twice.

`eval/report.py` is one of the six things CLAUDE.md section 7 lists as having existed without
executing: it imported fine while the comparison table it builds had never been regenerated.
This file drives it the way the grid does -- write per-configuration parquets to a directory,
call `merge_to`, read the table back -- rather than importing a function and checking a return.

The bug these tests pin was real and shipped: on 2026-12-26 the pre-gate-fix `gnn_lstm` record
was renamed `ablation_gnn_lstm_pregate.parquet`, which separated the FILES and nothing else. Both
still said `model=gnn_lstm, regime=scratch`, so the merge produced ten rows for five seeds and
`summarise_runs` averaged a gate-collapsed run with a fixed one.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from admet.eval.report import RUN_IDENTITY, merge_to, read_runs, summarise_runs


def _rows(*, model: str, regime: str = "scratch", score: float, seeds: int = 3) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "dataset": ["caco2_wang"] * seeds,
            "seed": list(range(seeds)),
            "model": [model] * seeds,
            "regime": [regime] * seeds,
            "metric": ["mae"] * seeds,
            "test_score": [score] * seeds,
        }
    )


def _write(directory: Path, name: str, frame: pd.DataFrame) -> Path:
    path = directory / f"ablation_{name}.parquet"
    frame.to_parquet(path, index=False)
    return path


def test_read_runs_merges_one_file_per_configuration(tmp_path: Path) -> None:
    _write(tmp_path, "gnn_scratch", _rows(model="gnn", score=0.40))
    _write(tmp_path, "lstm_scratch", _rows(model="lstm", score=0.35))

    merged = read_runs(tmp_path)

    assert len(merged) == 6
    assert set(merged["model"]) == {"gnn", "lstm"}


def test_read_runs_refuses_a_record_that_claims_one_run_twice(tmp_path: Path) -> None:
    """The exact shipped bug: two files, same identity columns, different conditions."""
    _write(tmp_path, "gnn_lstm_scratch", _rows(model="gnn_lstm", score=0.31))
    _write(tmp_path, "gnn_lstm_pregate", _rows(model="gnn_lstm", score=0.42))

    with pytest.raises(ValueError, match="share a run identity"):
        read_runs(tmp_path)


def test_the_collision_message_names_both_files_so_the_cause_is_findable(tmp_path: Path) -> None:
    _write(tmp_path, "gnn_lstm_scratch", _rows(model="gnn_lstm", score=0.31))
    _write(tmp_path, "gnn_lstm_pregate", _rows(model="gnn_lstm", score=0.42))

    with pytest.raises(ValueError) as caught:
        read_runs(tmp_path)

    message = str(caught.value)
    assert "ablation_gnn_lstm_scratch.parquet" in message
    assert "ablation_gnn_lstm_pregate.parquet" in message
    assert "distinct `regime`" in message


def test_a_distinct_regime_resolves_the_collision(tmp_path: Path) -> None:
    """The fix, driven end to end: relabel, and the same two files merge cleanly."""
    _write(tmp_path, "gnn_lstm_scratch", _rows(model="gnn_lstm", score=0.31))
    _write(tmp_path, "gnn_lstm_pregate", _rows(model="gnn_lstm", regime="pregate", score=0.42))

    merged = read_runs(tmp_path)

    assert len(merged) == 6
    assert set(merged["regime"]) == {"scratch", "pregate"}


def test_merge_to_writes_a_file_that_keeps_the_two_regimes_apart(tmp_path: Path) -> None:
    """Through `merge_to` and back off disk, which is what the grid runner actually does."""
    results = tmp_path / "results"
    results.mkdir()
    _write(results, "gnn_lstm_scratch", _rows(model="gnn_lstm", score=0.31))
    _write(results, "gnn_lstm_pregate", _rows(model="gnn_lstm", regime="pregate", score=0.42))

    out = merge_to(results, results / "ablation.parquet")

    assert out.exists() and out.stat().st_size > 0
    table = pd.read_parquet(out)
    assert "_source_file" not in table.columns, "the merge bookkeeping column must not be shipped"
    post = table[table["regime"] == "scratch"]["test_score"]
    pre = table[table["regime"] == "pregate"]["test_score"]
    assert post.mean() == pytest.approx(0.31)
    assert pre.mean() == pytest.approx(0.42)


def test_summarise_runs_reports_the_two_regimes_as_two_rows_not_one_average(tmp_path: Path) -> None:
    """What the collision would have corrupted: 0.31 and 0.42 must never average to 0.365."""
    _write(tmp_path, "gnn_lstm_scratch", _rows(model="gnn_lstm", score=0.31))
    _write(tmp_path, "gnn_lstm_pregate", _rows(model="gnn_lstm", regime="pregate", score=0.42))

    summary = summarise_runs(tmp_path)

    scores = sorted(summary["mean"].round(4))
    assert scores == [0.31, 0.42]
    assert 0.365 not in scores


def test_merge_to_rejects_rather_than_writing_an_ambiguous_table(tmp_path: Path) -> None:
    """A refused merge leaves no half-written file behind for a doc to quote."""
    results = tmp_path / "results"
    results.mkdir()
    _write(results, "gnn_lstm_scratch", _rows(model="gnn_lstm", score=0.31))
    _write(results, "gnn_lstm_pregate", _rows(model="gnn_lstm", score=0.42))

    with pytest.raises(ValueError, match="share a run identity"):
        merge_to(results, results / "ablation.parquet")

    assert not (results / "ablation.parquet").exists()


def test_a_single_file_is_checked_too(tmp_path: Path) -> None:
    """`read_runs` on one parquet takes the same guard: `write_results` can be bypassed."""
    doubled = pd.concat([_rows(model="gnn", score=0.31), _rows(model="gnn", score=0.42)])
    path = _write(tmp_path, "gnn_scratch", doubled)

    with pytest.raises(ValueError, match="share a run identity"):
        read_runs(path)


def test_the_identity_is_the_four_columns_write_results_keys_on() -> None:
    """Pinned: `write_results` dedupes on these, so the reader must check exactly these."""
    assert RUN_IDENTITY == ("dataset", "seed", "model", "regime")


def test_a_record_missing_the_identity_columns_is_passed_through(tmp_path: Path) -> None:
    """Older records predate `regime`; the guard must not reject what it cannot judge."""
    frame = pd.DataFrame({"dataset": ["caco2_wang"], "test_score": [0.4], "metric": ["mae"]})
    path = _write(tmp_path, "legacy", frame)

    assert len(read_runs(path)) == 1


def test_the_real_results_directory_merges_without_a_collision() -> None:
    """The repository's own record, which is where the shipped bug lived."""
    results = Path(__file__).resolve().parents[1] / "results"
    if not sorted(results.glob("ablation_*.parquet")):
        pytest.skip("no committed record in this checkout")

    merged = read_runs(results)

    keys = [column for column in RUN_IDENTITY if column in merged.columns]
    assert not merged.duplicated(subset=keys).any()
