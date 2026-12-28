"""One smoke test per CLI command: it exits non-zero when it cannot work, and when it reports
success its artefact is on disk and not empty.

**Why this file exists.** On 2026-12-26 two defects of the same shape were found within an hour of
each other, both on the command surface and both invisible to the 350-odd tests of the library
underneath it:

* `python -m admet.cli <anything>` imported the module, ran nothing and exited **0**. It was found
  only because a table that had been "regenerated" turned out to carry its old timestamp.
* `admet eval plots` printed `<figure> skipped: <reason>` for a figure it could not draw and
  exited **0**, so a sweep that produced no figures at all looked like a sweep that worked.

Neither is a bug in a function; both are bugs in the wiring between a command and its effect.
Every command in this project runs through that surface, and none of it had a test. The contract
checked here is therefore deliberately narrow and uniform:

1. ``--help`` exits 0, which proves the command is registered and its options parse.
2. Given input that makes its work impossible, it exits **non-zero**.
3. Where a success path is cheap to drive, the artefact it names exists and has a non-zero size.

`SMOKE` below must carry an entry for every registered command -- `test_every_command_is_covered`
fails if one is added without one. An entry may decline cases 2 or 3 by setting them to `None`,
but only with a `note` saying why, so an untested command is a recorded decision rather than an
oversight.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from admet.cli import app

runner = CliRunner()

#: Any command path, as it would be typed: ("eval", "plots") -> `admet eval plots`.
Command = tuple[str, ...]

#: Builds the fixture tree for a success run. Returns the arguments and the artefact promised.
SuccessCase = Callable[[Path], tuple[list[str], Path]]


@dataclass(frozen=True)
class Smoke:
    """How to drive one command, and what it must do."""

    failing: list[str] | None
    """Arguments that make the command's work impossible. It must exit non-zero."""

    success: SuccessCase | None
    """Builds a tree the command can succeed against, and names the artefact it must write."""

    note: str = ""
    """Required whenever `failing` or `success` is None: why this command declines that case."""


# ── fixture builders ──────────────────────────────────────────────────────────────
#: The run-record schema, as `results/*.parquet` actually carries it. Kept faithful to the real
#: files rather than minimal, so a schema change breaks these tests too.
def _runs(path: Path, *, model: str = "gnn", regime: str = "scratch") -> Path:
    rows = [
        {
            "dataset": dataset,
            "seed": seed,
            "task": task,
            "metric": metric,
            "test_score": score,
            "val_score": score,
            "n_train": 100,
            "n_val": 20,
            "n_test": 30,
            "epochs_run": 3,
            "best_epoch": 1,
            "model": model,
            "branches": model,
            "git_sha": "0" * 40,
            "params": 1234,
            "regime": regime,
            "gates": "{}",
            "config": "{}",
        }
        for dataset, task, metric, score in (
            ("ames", "binary", "roc-auc", 0.83),
            ("caco2_wang", "regression", "mae", 0.34),
        )
        for seed in (0, 1, 2)
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path)
    return path


def _baseline(path: Path) -> Path:
    rows = [
        {
            "dataset": dataset,
            "seed": seed,
            "task": task,
            "metric": metric,
            "test_score": score,
            "val_score": score,
            "n_train": 100,
            "n_val": 20,
            "n_test": 30,
            "n_features": 2254,
            "best_iteration": 7,
            "tuned": True,
            "params": "{}",
        }
        for dataset, task, metric, score in (
            ("ames", "binary", "roc-auc", 0.81),
            ("caco2_wang", "regression", "mae", 0.37),
        )
        for seed in (0, 1, 2)
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet(path)
    return path


def _processed_endpoint(directory: Path) -> Path:
    """One cleaned endpoint, carrying the columns the corpus exclusion check reads."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "ames.parquet"
    pd.DataFrame(
        {
            "smiles": ["CCO", "CCN", "c1ccccc1"],
            "inchikey": ["LFQSCWFLJHTTHZ-UHFFFAOYSA-N"] * 3,
            "y": [0, 1, 0],
            "split": ["train_val", "train_val", "test"],
        }
    ).to_parquet(path)
    return path


# ── success cases ─────────────────────────────────────────────────────────────────
def _success_leaderboard(tmp: Path) -> tuple[list[str], Path]:
    results = _runs(tmp / "results.parquet")
    out = tmp / "comparison.csv"
    # The committed published figures, deliberately: this command's whole job is the join
    # against them, and a synthetic stand-in would not exercise it.
    return (
        ["eval", "leaderboard", "--results", str(results), "--out", str(out)],
        out,
    )


def _success_report(tmp: Path) -> tuple[list[str], Path]:
    results = _runs(tmp / "results.parquet")
    baseline = _baseline(tmp / "baseline.parquet")
    out = tmp / "report.md"
    return (
        [
            "eval",
            "report",
            "--results",
            str(results),
            "--baseline",
            str(baseline),
            "--out",
            str(out),
        ],
        out,
    )


def _success_plots(tmp: Path) -> tuple[list[str], Path]:
    results = _runs(tmp / "results.parquet")
    out_dir = tmp / "figures"
    # --allow-missing because the loss curves and gate heatmap need an MLflow store and a fusion
    # run. The artefact asserted below is the one this input can actually produce.
    return (
        [
            "eval",
            "plots",
            "--results",
            str(results),
            "--out",
            str(out_dir),
            "--allow-missing",
        ],
        out_dir / "ablation_grid.png",
    )


def _success_export(tmp: Path) -> tuple[list[str], Path]:
    results = _runs(tmp / "results.parquet")
    baseline = _baseline(tmp / "baseline.parquet")
    releases = tmp / "releases"
    return (
        [
            "export",
            "--version",
            "v0.0.1-smoke",
            "--results",
            str(results),
            "--baseline",
            str(baseline),
            "--releases",
            str(releases),
            "--checkpoints",
            str(tmp / "checkpoints"),
            "--no-weights",
        ],
        releases / "v0.0.1-smoke" / "model_card.json",
    )


def _success_stage1_corpus(tmp: Path) -> tuple[list[str], Path]:
    raw = tmp / "zinc" / "zinc.csv"
    raw.parent.mkdir(parents=True, exist_ok=True)
    # logP/qed/SAS ride along exactly as the distributed file ships them; build_corpus must drop
    # them by name (CLAUDE.md section 1) rather than carry them into the corpus.
    pd.DataFrame(
        {
            "smiles": ["CCO", "CCN", "c1ccccc1O", "CC(=O)Oc1ccccc1C(=O)O"],
            "logP": [-0.1, -0.2, 1.4, 1.2],
            "qed": [0.4, 0.4, 0.5, 0.6],
            "SAS": [2.1, 2.2, 1.8, 2.0],
        }
    ).to_csv(raw, index=False)
    out = tmp / "corpus.parquet"
    return (
        [
            "stage1",
            "corpus",
            "--raw",
            str(raw),
            "--processed-dir",
            str(_processed_endpoint(tmp / "processed").parent),
            "--out",
            str(out),
        ],
        out,
    )


def _success_feasibility_data(tmp: Path) -> tuple[list[str], Path]:
    raw = tmp / "uspto"
    raw.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "id": ["r1", "r2"],
            "rxn_smiles": [
                "CCO.CC(=O)O>>CC(=O)OCC",
                "c1ccccc1Br.CCO>>c1ccccc1OCC",
            ],
            "class": [1, 2],
        }
    ).to_csv(raw / "uspto50k_retrosim.csv", index=False)
    out = tmp / "reactions.parquet"
    return (
        [
            "feasibility",
            "data",
            "--raw",
            str(raw),
            "--out",
            str(out),
            "--drop-log",
            str(tmp / "uspto_drops.csv"),
        ],
        out,
    )


# ── the registry ──────────────────────────────────────────────────────────────────
SMOKE: dict[Command, Smoke] = {
    ("data", "download"): Smoke(
        # download_all() creates raw_dir before it touches the network, so a regular file where
        # the directory should be fails without any download being attempted.
        failing=["data", "download", "--raw-dir", "{file}"],
        success=None,
        note="A successful download needs the network and ~22 benchmarks; covered by "
        "test_download.py, which stubs the source.",
    ),
    ("data", "prepare"): Smoke(
        failing=["data", "prepare", "--dataset", "ames", "--raw-dir", "{empty}"],
        success=None,
        note="Needs the raw TDC tree. Covered by test_prepare.py against real fixtures.",
    ),
    ("data", "gate"): Smoke(
        failing=["data", "gate", "--processed-dir", "{empty}"],
        success=None,
        note="Passing the gate needs all 22 endpoints prepared; it is a phase-1 exit check, "
        "not something a unit test can satisfy cheaply.",
    ),
    ("baseline",): Smoke(
        failing=["baseline", "--dataset", "ames", "--featurised-dir", "{empty}"],
        success=None,
        note="Training XGBoost on real features takes minutes; covered by test_baseline.py.",
    ),
    ("train", "model"): Smoke(
        failing=["train", "model", "--dataset", "ames", "--featurised-dir", "{empty}"],
        success=None,
        note="Even --smoke needs featurised artefacts on disk; the branches themselves are "
        "covered by test_branches.py and test_gnn.py.",
    ),
    ("eval", "ablation"): Smoke(
        # CORRECTION, 2026-12-26: the note here previously said this command "launches the full
        # grid on the real data tree, so it cannot be invoked safely from a test". That was
        # wrong -- it never trained anything, it printed a fixed block of shell. It now reports
        # grid progress from --results and emits the outstanding commands under --dry-run.
        failing=["eval", "ablation", "--configs", "{missing}"],
        success=None,
        note="Reports to stdout and writes no artefact, so case 3 does not apply. Its output is "
        "asserted by test_eval_ablation_reports_every_configuration below.",
    ),
    ("eval", "plots"): Smoke(
        failing=["eval", "plots", "--results", "{missing}", "--out", "{tmp}/figures"],
        success=_success_plots,
    ),
    ("eval", "leaderboard"): Smoke(
        failing=["eval", "leaderboard", "--results", "{missing}", "--out", "{tmp}/out.csv"],
        success=_success_leaderboard,
    ),
    ("eval", "applicability"): Smoke(
        failing=[
            "eval",
            "applicability",
            "--featurised-dir",
            "{empty}",
            "--processed-dir",
            "{empty}",
            "--out",
            "{tmp}/applicability.json",
        ],
        success=None,
        note="Needs fingerprints.npy and a fold index per endpoint; the thresholds themselves "
        "are covered by test_applicability.py.",
    ),
    ("eval", "report"): Smoke(
        failing=["eval", "report", "--results", "{missing}"],
        success=_success_report,
    ),
    ("feasibility", "data"): Smoke(
        failing=["feasibility", "data", "--raw", "{empty}", "--out", "{tmp}/reactions.parquet"],
        success=_success_feasibility_data,
    ),
    ("feasibility", "train"): Smoke(
        failing=["feasibility", "train", "--reactions", "{missing}", "--out-dir", "{tmp}/feas"],
        success=None,
        note="Training the seq2seq takes hours; the model is covered by "
        "test_feasibility_model.py and test_feasibility_not_sascore.py.",
    ),
    ("feasibility", "evaluate"): Smoke(
        failing=[
            "feasibility",
            "evaluate",
            "--checkpoint",
            "{missing}",
            "--vocab",
            "{missing}",
            "--reactions",
            "{missing}",
        ],
        success=None,
        note="Needs a trained checkpoint, which no test produces yet.",
    ),
    ("feasibility", "plots"): Smoke(
        failing=[
            "feasibility",
            "plots",
            "--metrics",
            "{missing}",
            "--card",
            "{missing}",
            "--results",
            "{missing}",
            "--baselines",
            "{missing}",
            "--audit",
            "{missing}",
            "--ceiling",
            "{missing}",
            "--out",
            "{tmp}/figures",
        ],
        success=None,
        note="The success path needs six committed records, so it is driven over fixtures in "
        "tests/test_feasibility_plots.py rather than here. The failing path is the one that "
        "matters at this level: with every record absent the command must exit non-zero rather "
        "than draw nothing and report success.",
    ),
    ("stage1", "corpus"): Smoke(
        failing=["stage1", "corpus", "--raw", "{missing}", "--out", "{tmp}/corpus.parquet"],
        success=_success_stage1_corpus,
    ),
    ("stage1", "train"): Smoke(
        failing=[
            "stage1",
            "train",
            "--objective",
            "gnn",
            "--corpus",
            "{missing}",
            "--out",
            "{tmp}/stage1",
        ],
        success=None,
        note="Stage-1 training is a multi-hour run; covered by test_stage1.py.",
    ),
    ("export",): Smoke(
        failing=["export", "--version", "v0.0.1", "--results", "{missing}"],
        success=_success_export,
    ),
}


def _registered(prefix: Command, typer_app: object) -> list[Command]:
    """Every command path under `typer_app`, as it would be typed."""
    found = [(*prefix, c.name) for c in typer_app.registered_commands if c.name]  # type: ignore[attr-defined]
    for group in typer_app.registered_groups:  # type: ignore[attr-defined]
        if group.name:
            found.extend(_registered((*prefix, group.name), group.typer_instance))
    return found


COMMANDS = sorted(_registered((), app))


def _resolve(args: list[str], tmp: Path) -> list[str]:
    """Fill the placeholders a registry entry uses for paths it needs built."""
    empty = tmp / "empty"
    empty.mkdir(parents=True, exist_ok=True)
    a_file = tmp / "a-file"
    a_file.write_text("not a directory\n", encoding="utf-8")
    table = {
        "{empty}": str(empty),
        "{missing}": str(tmp / "does-not-exist"),
        "{file}": str(a_file),
        "{tmp}": str(tmp),
    }
    return [table.get(arg, arg.replace("{tmp}", str(tmp))) for arg in args]


def test_every_command_is_covered() -> None:
    """A new command cannot be added without a smoke entry."""
    assert set(COMMANDS) == set(SMOKE), {
        "registered but not in SMOKE": sorted(set(COMMANDS) - set(SMOKE)),
        "in SMOKE but not registered": sorted(set(SMOKE) - set(COMMANDS)),
    }


@pytest.mark.parametrize("command", [c for c, s in SMOKE.items() if not (s.failing and s.success)])
def test_a_declined_case_carries_a_reason(command: Command) -> None:
    """Declining a case is allowed; declining it silently is not."""
    assert SMOKE[command].note, f"{' '.join(command)} declines a case without saying why"


@pytest.mark.parametrize("command", COMMANDS, ids=[" ".join(c) for c in COMMANDS])
def test_help_exits_zero(command: Command) -> None:
    """The command is registered and its options parse."""
    result = runner.invoke(app, [*command, "--help"])
    assert result.exit_code == 0, result.output
    assert command[-1] in result.output or "Usage" in result.output


@pytest.mark.parametrize(
    "command",
    [c for c, s in SMOKE.items() if s.failing],
    ids=[" ".join(c) for c, s in SMOKE.items() if s.failing],
)
def test_impossible_input_exits_non_zero(command: Command, tmp_path: Path) -> None:
    """The defect this file exists for: a command that cannot do its work must say so."""
    failing = SMOKE[command].failing
    assert failing is not None
    result = runner.invoke(app, _resolve(failing, tmp_path))
    assert result.exit_code != 0, (
        f"`admet {' '.join(command)}` exited 0 on input it cannot work with.\n"
        f"output: {result.output}"
    )


@pytest.mark.parametrize(
    "command",
    [c for c, s in SMOKE.items() if s.success],
    ids=[" ".join(c) for c, s in SMOKE.items() if s.success],
)
def test_success_writes_a_non_empty_artefact(command: Command, tmp_path: Path) -> None:
    """Exit 0 is not evidence of work; the named artefact on disk is."""
    build = SMOKE[command].success
    assert build is not None
    args, artefact = build(tmp_path)
    result = runner.invoke(app, args)
    assert result.exit_code == 0, f"`admet {' '.join(command)}` failed:\n{result.output}"
    assert artefact.exists(), (
        f"`admet {' '.join(command)}` exited 0 but {artefact} was never written.\n"
        f"output: {result.output}"
    )
    assert artefact.stat().st_size > 0, f"{artefact} was written empty"


def test_module_entrypoint_runs_the_app(tmp_path: Path) -> None:
    """`python -m admet.cli` must execute, not import-and-exit.

    This is the 2026-12-26 regression. `src/admet/cli.py` had no `if __name__ == "__main__"`
    guard, so every `python -m admet.cli ...` invocation did nothing and reported success. The
    CliRunner cannot catch it -- it calls `app()` directly -- so this one goes through a
    subprocess, which is the only way the defect is visible.
    """
    help_run = subprocess.run(
        [sys.executable, "-m", "admet.cli", "--help"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert help_run.returncode == 0, help_run.stderr
    assert "Usage" in help_run.stdout

    unknown = subprocess.run(
        [sys.executable, "-m", "admet.cli", "no-such-command"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert unknown.returncode != 0, (
        "`python -m admet.cli no-such-command` exited 0 -- the __main__ guard is missing again, "
        f"so the module imports and returns without running the app.\nstdout: {unknown.stdout}"
    )


def _grid_fixture(tmp: Path) -> tuple[Path, Path]:
    """A miniature config tree and a record covering part of it."""
    (tmp / "configs" / "data").mkdir(parents=True)
    (tmp / "configs" / "model").mkdir(parents=True)
    for endpoint in ("ames", "caco2_wang"):
        (tmp / "configs" / "data" / f"{endpoint}.yaml").write_text("task: binary\n")
    for model in ("gnn", "gnn_lstm", "gnn_h64", "gnn_l2"):
        (tmp / "configs" / "model" / f"{model}.yaml").write_text(f"name: {model}\n")
    return tmp / "configs", _runs(tmp / "results.parquet", model="gnn")


def test_eval_ablation_reports_every_configuration(tmp_path: Path) -> None:
    """The architecture-sweep variants are excluded, and `gnn_lstm` is NOT one of them.

    This is a regression test. The first version filtered them with
    `startswith("gnn_h") or startswith("gnn_l")`, and `gnn_l` as a prefix also matches
    `gnn_lstm` -- so a configuration holding 30 completed runs was reported as absent from the
    grid entirely. Prefix matching on config names is how that happens; the filter now matches
    `^gnn_[hl]\\d+$` exactly.
    """
    configs, results = _grid_fixture(tmp_path)
    result = runner.invoke(
        app, ["eval", "ablation", "--configs", str(configs), "--results", str(results)]
    )
    assert result.exit_code == 0, result.output
    assert "gnn_lstm" in result.output, "gnn_lstm was filtered out as an architecture variant"
    assert "gnn_h64" not in result.output, "an architecture-sweep variant leaked into the grid"
    assert "gnn_l2" not in result.output, "an architecture-sweep variant leaked into the grid"


def test_eval_ablation_counts_completed_runs(tmp_path: Path) -> None:
    """Progress is read from the record, not asserted."""
    configs, results = _grid_fixture(tmp_path)
    result = runner.invoke(
        app,
        [
            "eval",
            "ablation",
            "--configs",
            str(configs),
            "--results",
            str(results),
            "--seeds",
            "0,1,2",
        ],
    )
    assert result.exit_code == 0, result.output
    # The fixture records gnn on 2 endpoints x 3 seeds = 6 of 2 configs x 2 endpoints x 3 seeds.
    assert "6 of 12 runs complete" in result.output, result.output


def test_eval_ablation_dry_run_names_the_outstanding_work(tmp_path: Path) -> None:
    configs, results = _grid_fixture(tmp_path)
    result = runner.invoke(
        app,
        [
            "eval",
            "ablation",
            "--configs",
            str(configs),
            "--results",
            str(results),
            # The fixture records seeds 0-2 only; asking for the default 0-4 would leave gnn
            # outstanding too and the assertion below would be testing nothing.
            "--seeds",
            "0,1,2",
            "--dry-run",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "admet train model --model gnn_lstm" in result.output
    # gnn is complete for every endpoint at these seeds, so it has nothing outstanding.
    assert "--model gnn --dataset" not in result.output, result.output


# --------------------------------------------------------------------------------------------
# Entry-point parity. Added 2026-12-29 after `feasibility plots` was unreachable via `python -m`.
#
# The command had been appended to the end of cli.py -- the natural place -- which is BELOW the
# `if __name__ == "__main__"` guard. Under `python -m` the module runs top to bottom, so `app()`
# fired before the command was registered and the CLI reported `No such command`. The console
# script imports the module fully first, so `admet feasibility plots` worked and the bug was
# invisible from the way a developer actually runs it.
#
# CLAUDE.md §7 lists the MISSING guard as one of the six things that never ran. This is its mirror
# image: a guard in the wrong place silently truncates the command set on one entry point only.
# --------------------------------------------------------------------------------------------


def _registered_commands() -> list[tuple[str, ...]]:
    """Every (group, command) pair the app has, read from the app rather than listed by hand."""
    from admet.cli import app

    found: list[tuple[str, ...]] = [(info.name or "",) for info in app.registered_commands]
    for group in app.registered_groups:
        name = group.name or ""
        typer_instance = group.typer_instance
        if typer_instance is None:  # pragma: no cover - defensive
            continue
        found.extend((name, info.name or "") for info in typer_instance.registered_commands)
    return [path for path in found if all(part for part in path)]


def test_the_app_registers_commands_at_all() -> None:
    """The must-pass case. An empty list would make the parity test below vacuously true."""
    commands = _registered_commands()

    assert len(commands) > 5, f"only found {commands}; the reflection is probably wrong"
    assert ("feasibility", "plots") in commands


@pytest.mark.parametrize("path", _registered_commands(), ids=lambda path: "-".join(path))
def test_every_command_is_reachable_through_python_dash_m(path: tuple[str, ...]) -> None:
    """`python -m admet.cli <group> <command> --help` must resolve for every registered command.

    This is the check that would have failed on `feasibility plots`. It is parametrised over the
    app's own registry rather than a hand-written list, so a command added below the guard in
    future fails here without anyone remembering to add it.
    """
    result = subprocess.run(
        [sys.executable, "-m", "admet.cli", *path, "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert "No such command" not in result.stderr, (
        f"`python -m admet.cli {' '.join(path)}` cannot see the command. It is almost certainly "
        'defined BELOW the `if __name__ == "__main__"` guard in cli.py, which runs app() before '
        f"the definition is reached.\n{result.stderr}"
    )
    assert result.returncode == 0, result.stderr
