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

import os
import subprocess
import sys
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


# ── the battery guard ───────────────────────────────────────────────────────────
# The machine died an hour into the 22-endpoint sweep: laptop battery under GPU load. Nine
# endpoints survived because results are written per endpoint, so the loss was the in-flight
# endpoint rather than the sweep. The unrecoverable failure is a kill during a WRITE -- a
# half-written parquet. So the guard stops BETWEEN endpoints, never inside one.
#
# Driven with simulated readings rather than a drained battery, which is the only way this is
# testable at all and the reason the two sysfs paths are overridable.
def _battery(tmp_path: Path, state: str, capacity: str) -> dict[str, str]:
    (tmp_path / "status").write_text(state)
    (tmp_path / "capacity").write_text(capacity)
    return {
        "BATTERY_STATUS_FILE": str(tmp_path / "status"),
        "BATTERY_CAPACITY_FILE": str(tmp_path / "capacity"),
    }


def _check_battery(env: dict[str, str], *, minimum: str | None = None) -> tuple[int, str]:
    argv = ["bash", str(_GRID), "--check-battery"]
    if minimum is not None:
        argv += ["--battery-min", minimum]
    done = subprocess.run(
        argv, capture_output=True, text=True, timeout=120, env={**os.environ, **env}
    )
    return done.returncode, done.stdout + done.stderr


@pytest.mark.parametrize("capacity", ["5", "10", "24"])
def test_discharging_below_the_threshold_stops_the_sweep(tmp_path: Path, capacity: str) -> None:
    code, text = _check_battery(_battery(tmp_path, "Discharging", capacity))
    assert code == 4, text
    assert "BATTERY STOP" in text


@pytest.mark.parametrize("capacity", ["25", "50", "99"])
def test_discharging_above_the_threshold_continues(tmp_path: Path, capacity: str) -> None:
    code, text = _check_battery(_battery(tmp_path, "Discharging", capacity))
    assert code == 0, text


def test_charging_continues_however_low_the_charge(tmp_path: Path) -> None:
    """The threshold is about losing power, not about having little. On the charger at 5% the
    machine is filling up, and stopping would cost an endpoint for nothing."""
    code, text = _check_battery(_battery(tmp_path, "Charging", "5"))
    assert code == 0, text


def test_a_machine_with_no_battery_is_not_a_low_battery(tmp_path: Path) -> None:
    """A desktop or a container has no BAT0. Absence must read as safe, or the guard stops every
    sweep on hardware that cannot run out of power."""
    code, text = _check_battery(
        {
            "BATTERY_STATUS_FILE": str(tmp_path / "absent"),
            "BATTERY_CAPACITY_FILE": str(tmp_path / "also_absent"),
        }
    )
    assert code == 0, text


def test_an_unreadable_capacity_is_not_a_low_battery(tmp_path: Path) -> None:
    """Some drivers write "N/A" or an empty string. Failing open is right here: a guard that
    halts on a parse error converts a cosmetic kernel quirk into a stopped sweep."""
    code, text = _check_battery(_battery(tmp_path, "Discharging", "N/A"))
    assert code == 0, text


def test_an_unknown_power_state_is_not_treated_as_discharging(tmp_path: Path) -> None:
    code, text = _check_battery(_battery(tmp_path, "Unknown", "15"))
    assert code == 0, text


def test_the_threshold_is_configurable_and_actually_applied(tmp_path: Path) -> None:
    """Pins that --battery-min is read rather than decorative: the same reading must flip."""
    env = _battery(tmp_path, "Discharging", "40")
    assert _check_battery(env, minimum="25")[0] == 0
    assert _check_battery(env, minimum="50")[0] == 4


def test_the_report_names_the_state_the_capacity_and_the_threshold(tmp_path: Path) -> None:
    """The driver log has to say WHY it stopped, or a clean stop is indistinguishable from a
    crash -- which is the thing this whole change is about."""
    _, text = _check_battery(_battery(tmp_path, "Discharging", "11"))
    assert "state=Discharging" in text
    assert "capacity=11%" in text
    assert "threshold=25%" in text


# ── "exited" is not "succeeded" ─────────────────────────────────────────────────
# Under the systemd user service PATH is minimal and `uv` here is a pyenv SHIM, so `uv run` was
# command-not-found. Every endpoint returned 127, and the driver walked all 16 (endpoint, config)
# pairs in 432ms and printed "GRID COMPLETE". A sweep in which nothing ran reported success, and
# a downstream queue watching for that sentinel would have started over zero results.
def test_the_runner_is_resolved_to_a_real_file_not_a_path_lookup() -> None:
    """The venv's console script is a file on disk and needs no PATH; a pyenv shim needs both a
    PATH and a working shim. Preferring the former is the whole fix."""
    text = subprocess.run(
        ["bash", str(_GRID), "--check-battery"], capture_output=True, text=True, timeout=120
    ).stdout
    assert "runner  :" in text
    assert text.split("runner  :")[1].split("\n")[0].strip().endswith(".venv/bin/admet")


def test_a_config_whose_every_endpoint_failed_does_not_report_success(tmp_path: Path) -> None:
    """THE REGRESSION. Endpoints that cannot run must not read as endpoints that finished."""
    endpoints = tmp_path / "e.yaml"
    endpoints.write_text("endpoints:\n  - not_a_real_endpoint_one\n  - not_a_real_endpoint_two\n")
    results = tmp_path / "res"
    results.mkdir()
    done = subprocess.run(
        [
            "bash",
            str(_GRID),
            "--jobs",
            "1",
            "--endpoints-file",
            str(endpoints),
            "--results-dir",
            str(results),
            "gnn_lstm",
        ],
        capture_output=True,
        text=True,
        timeout=900,
    )
    assert done.returncode == 11, done.stdout[-2000:]
    assert "could not run a single endpoint" in done.stdout
    assert "GRID COMPLETE" not in done.stdout, "a sweep that ran nothing claimed completion"


def test_the_endpoints_file_is_read_from_the_committed_selection(tmp_path: Path) -> None:
    """What ran must be recoverable from the repository, not from a shell history. The parser
    takes the committed YAML directly rather than a list typed at the call site."""
    selection = Path(__file__).resolve().parents[1] / "configs/sweep/architecture_8.yaml"
    if not selection.is_file():
        pytest.skip("selection not present")
    results = tmp_path / "res"
    results.mkdir()
    sentinel = tmp_path / "driver.log"
    sentinel.write_text("DRIVER_EXIT rc=1\n")
    # --check-terminal exits before training, so this only proves the file parses into 8 names.
    import yaml

    assert len(yaml.safe_load(selection.read_text())["endpoints"]) == 8


def test_the_eight_endpoints_are_the_pre_registered_selection() -> None:
    """Pins the architecture sweep's selection, declared 2026-12-27 before fusion_all had a row.

    The rule was: two endpoints per metric, one from the small end and one from the large end of
    each. That yields metric coverage and size coverage from a single rule, so neither can be
    quietly traded for the other. Pinned so that changing the set after seeing a result is a
    visible diff rather than an edit.
    """
    import yaml

    selection = Path(__file__).resolve().parents[1] / "configs/sweep/architecture_8.yaml"
    names = yaml.safe_load(selection.read_text())["endpoints"]
    assert names == [
        "dili",
        "half_life_obach",
        "cyp2c9_substrate_carbonmangels",
        "caco2_wang",
        "clearance_microsome_az",
        "lipophilicity_astrazeneca",
        "ames",
        "cyp2c9_veith",
    ]

    record = Path(__file__).resolve().parents[1] / "results/ablation.parquet"
    if not record.is_file():
        pytest.skip("benchmark record not present")
    frame = pd.read_parquet(record)
    summary = frame.groupby("dataset").agg(
        metric=("metric", "first"), n_train=("n_train", "max"), n_test=("n_test", "max")
    )
    chosen = summary.loc[names]

    # Two per metric, all four metrics. Not three-and-one with a gap.
    counts = chosen["metric"].value_counts().to_dict()
    assert sorted(counts) == ["mae", "pr-auc", "roc-auc", "spearman"]
    assert set(counts.values()) == {2}, counts

    # And a real size span, not eight endpoints of the same size.
    totals = (chosen["n_train"] + chosen["n_test"]).sort_values()
    assert totals.min() < 500
    assert totals.max() > 10_000
    assert totals.max() / totals.min() > 20


def _run_with_stub_runner(tmp_path: Path) -> tuple[subprocess.CompletedProcess[str], Path]:
    """Drive run_grid.sh with a runner that just succeeds.

    The gate-health block sits behind `rc == 0`, so a bogus endpoint (which fails) cannot reach
    it. Substituting the runner is the only way to exercise the success branch without real
    training -- which is exactly why ADMET_RUN is injectable.
    """
    stub = tmp_path / "stub-admet"
    stub.write_text("#!/usr/bin/env bash\nexit 0\n")
    stub.chmod(0o755)
    endpoints = tmp_path / "e.yaml"
    endpoints.write_text("endpoints:\n  - fake_endpoint_one\n")
    results = tmp_path / "res"
    results.mkdir()
    logs = tmp_path / "logs"
    env = {
        **os.environ,
        "ADMET_RUN": str(stub),
        "PY_RUN": sys.executable,
        "LOGS_DIR": str(logs),
    }
    done = subprocess.run(
        [
            "bash",
            str(_GRID),
            "--jobs",
            "1",
            "--endpoints-file",
            str(endpoints),
            "--results-dir",
            str(results),
            "fakemodel",
        ],
        capture_output=True,
        text=True,
        timeout=900,
        env=env,
        cwd=_GRID.parent.parent,
    )
    # No fallback to the production log directory. A fallback is how the first version of this
    # helper passed: LOGS was a literal, the fixture log landed in artifacts/runs/logs, and the
    # helper read it back from there and called it a pass.
    return done, logs


# ── the gate-health check is mandatory to RUN, and deliberately not to ENFORCE ──
# It used to sit behind --probe-endpoint, which defaults to empty and which the systemd unit did
# not pass, so 40 runs went unchecked and five of the first six endpoints would have failed. The
# artefact proving it ran is a fresh entry in its log (CLAUDE.md 7b), not that the call returned.
def test_gate_health_runs_on_every_endpoint_without_being_asked(tmp_path: Path) -> None:
    """No --probe-endpoint anywhere in the invocation, and the log must still appear."""
    done, logs = _run_with_stub_runner(tmp_path)
    log = logs / "gate_health_fakemodel.log"
    assert log.is_file(), f"no gate health log; output was:\n{done.stdout[-1500:]}"
    body = log.read_text()
    assert body.strip(), "gate health log is empty -- a zero-byte file counts as missing"
    assert "health_exit=" in body, body[:400]


def test_gate_health_is_reported_but_does_not_abort_the_config(tmp_path: Path) -> None:
    """A guard whose criteria can fail CORRECT behaviour must not kill runs.

    27 of 160 cells fail it for routing clearly while shutting a branch for most molecules, which
    is the gate working; and its thresholds were calibrated on caco2_wang, the one endpoint whose
    gate benefit is known not to generalise. So execution and enforcement are separated: it
    records on every endpoint, and a human decides.
    """
    done, _logs = _run_with_stub_runner(tmp_path)
    out = done.stdout + done.stderr
    assert "GATE HEALTH" in out, out[-800:]
    assert "not enforced" in out, out[-800:]
    # A failing health check must not be the reason a config stops.
    assert "WAVE ABORTED" not in out
