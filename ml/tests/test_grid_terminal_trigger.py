"""The queue trigger in scripts/run_grid.sh, driven as a subprocess.

`--wait-for X` originally waited for X to reach 22/22, which is a SUCCESS-ONLY trigger: if the
upstream wave ends at 20/22 because two endpoints error, the condition never becomes true, the
48-hour deadline expires and the queued wave silently never runs. That is the same failure class
as the `nohup` teardowns and the probe verdict that only went to stdout -- a job that did not
happen with nothing on disk saying so.

These drive the real script with `--check-terminal`, which evaluates the condition once and exits
without training: 0 = this wave would start, 3 = it would keep waiting.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pandas as pd
import pytest

_GRID = Path(__file__).resolve().parents[1] / "scripts" / "run_grid.sh"
ALL_22 = [f"endpoint_{i:02d}" for i in range(22)]


def _record(path: Path, endpoints: list[str]) -> None:
    pd.DataFrame(
        [
            {"dataset": name, "seed": seed, "metric": "mae", "test_score": 0.4, "model": "x"}
            for name in endpoints
            for seed in range(5)
        ]
    ).to_parquet(path)


def _check(results: Path, *, sentinel: Path | None = None, config: str = "gnn_lstm") -> int:
    argv = [
        "bash",
        str(_GRID),
        "--wait-for",
        config,
        "--results-dir",
        str(results),
        "--check-terminal",
    ]
    if sentinel is not None:
        argv += ["--wait-sentinel", str(sentinel)]
    return subprocess.run(argv, capture_output=True, text=True, timeout=180).returncode


def _output(results: Path, sentinel: Path, config: str = "gnn_lstm") -> str:
    done = subprocess.run(
        [
            "bash",
            str(_GRID),
            "--wait-for",
            config,
            "--results-dir",
            str(results),
            "--wait-sentinel",
            str(sentinel),
            "--check-terminal",
        ],
        capture_output=True,
        text=True,
        timeout=180,
    )
    return done.stdout + done.stderr


@pytest.fixture
def results(tmp_path: Path) -> Path:
    out = tmp_path / "results"
    out.mkdir()
    return out


def test_a_complete_upstream_wave_starts_the_queued_one(results: Path) -> None:
    _record(results / "ablation_gnn_lstm_scratch.parquet", ALL_22)
    assert _check(results) == 0


def test_an_unfinished_upstream_wave_keeps_the_queued_one_waiting(results: Path) -> None:
    """The ordinary case: still running, nothing terminal, keep waiting."""
    _record(results / "ablation_gnn_lstm_scratch.parquet", ALL_22[:12])
    sentinel = results / "driver.log"
    sentinel.write_text("=== grid start ===\nstill going\n")
    assert _check(results, sentinel=sentinel) == 3


def test_an_upstream_wave_that_died_short_still_starts_the_queued_one(results: Path) -> None:
    """THE REGRESSION. 20 of 22 and the upstream driver has exited: a success-only trigger waits
    forever here and the queued wave never runs. A run over 20 endpoints is worth having."""
    _record(results / "ablation_gnn_lstm_scratch.parquet", ALL_22[:20])
    sentinel = results / "driver.log"
    sentinel.write_text("=== grid start ===\nboom\nDRIVER_EXIT rc=1 at=2026-12-27T04:00:00+01:00\n")
    assert _check(results, sentinel=sentinel) == 0


def test_the_normal_completion_sentinel_also_counts_as_terminal(results: Path) -> None:
    _record(results / "ablation_gnn_lstm_scratch.parquet", ALL_22[:20])
    sentinel = results / "driver.log"
    sentinel.write_text("=== GRID COMPLETE 2026-12-27T04:00:00+01:00 ===\n")
    assert _check(results, sentinel=sentinel) == 0


def test_a_missing_sentinel_file_is_not_treated_as_terminal(results: Path) -> None:
    """A path that does not exist must not read as "upstream finished". Otherwise a typo in the
    sentinel path silently converts the queue into "start immediately"."""
    _record(results / "ablation_gnn_lstm_scratch.parquet", ALL_22[:5])
    assert _check(results, sentinel=results / "nope.log") == 3


def test_no_record_at_all_is_not_terminal_without_a_sentinel(results: Path) -> None:
    """Nothing has run yet. Without a sentinel this must wait, not barrel ahead."""
    assert _check(results) == 3


def test_the_outstanding_count_is_reported_so_the_log_says_what_was_missing(
    results: Path,
) -> None:
    """The missing list has to reach the driver's LOG FILE, not just the screen buffer -- the
    whole point of the fix is that a short wave leaves evidence on disk."""
    _record(results / "ablation_gnn_lstm_scratch.parquet", ALL_22[:20])
    sentinel = results / "driver.log"
    sentinel.write_text("DRIVER_EXIT rc=1\n")
    text = _output(results, sentinel)
    assert "TERMINAL incomplete" in text
    assert "gnn_lstm:20/22" in text
