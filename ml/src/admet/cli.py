"""The one entrypoint. Every command is driven by a Hydra config, never by edited constants.

    admet data download                                  # all 22 endpoints
    admet data prepare data=caco2_wang                   # clean + featurise one endpoint
    admet data gate                                      # run the phase 1 gate checks
    admet baseline run --multirun data=glob(*) seed=0,1,2,3,4
    admet train model data=bbb_martins model=fusion_all seed=3
    admet eval ablation
    admet export --version 1.2.0

Hydra composes the config from the named groups and writes the fully resolved file into the run
directory. That resolved file, plus the seed, is the complete description of the run
(09-EXPERIMENT-PROTOCOL section 1).
"""

from __future__ import annotations

import functools
import logging
import re
from collections.abc import Callable
from pathlib import Path

import typer

from admet.data.download import DataSourceUnavailableError, download_all

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="ADMET prediction over the 22 TDC benchmarks.",
)

data_app = typer.Typer(no_args_is_help=True, help="Phase 1: download, clean, featurise, gate.")
train_app = typer.Typer(no_args_is_help=True, help="Phase 3+: train a model from a config.")
eval_app = typer.Typer(no_args_is_help=True, help="Metrics, ablation grid, report tables.")
feasibility_app = typer.Typer(no_args_is_help=True, help="Retrosynthesis: train, evaluate, score.")
stage1_app = typer.Typer(
    no_args_is_help=True,
    help="Stage 1: self-supervised training of our own encoders on unlabelled molecules.",
)

app.add_typer(data_app, name="data")
app.add_typer(train_app, name="train")
app.add_typer(eval_app, name="eval")
app.add_typer(feasibility_app, name="feasibility")
app.add_typer(stage1_app, name="stage1")


def _configure_logging() -> None:
    """One place for the CLI's logging setup, so every command reports the same way."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


def _endpoint_names(configs: Path) -> list[str]:
    """The endpoint names, read from the generated config group rather than hardcoded.

    Hardcoding 22 names here would be a second source of truth for the benchmark's membership,
    and the generated configs are the first (CLAUDE.md section 2).
    """
    return sorted(p.stem for p in (configs / "data").glob("*.yaml"))


def _endpoint_tasks(configs: Path) -> dict[str, str]:
    """Map endpoint -> task, so classification duplicates collapse by majority not median."""
    import yaml

    tasks: dict[str, str] = {}
    for path in (configs / "data").glob("*.yaml"):
        tasks[path.stem] = str(yaml.safe_load(path.read_text()).get("task", "regression"))
    return tasks


# ── data ──────────────────────────────────────────────────────────────────────────
@data_app.command("download")
def data_download(
    raw_dir: Path = typer.Option(
        Path("../data/raw"),
        help="The immutable raw layer. data/ is a sibling of ml/, not a child of it.",
    ),
    force: bool = typer.Option(False, "--force", help="Re-download even if a local copy exists."),
) -> None:
    """Pull all 22 TDC benchmarks into the raw layer. Idempotent."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        names = download_all(raw_dir, force=force)
    except DataSourceUnavailableError as exc:
        # Exit 1 with the explanation, not a traceback. The usual cause is a planned Dataverse
        # outage, which is not a bug in this project and should not read like one.
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from None

    typer.echo(f"Downloaded {len(names)} benchmarks into {raw_dir}")
    for name in names:
        typer.echo(f"  {name}")


@data_app.command("prepare")
def data_prepare(
    dataset: str = typer.Option(
        "all", "--dataset", help="One endpoint name, or 'all' for every processed endpoint."
    ),
    seeds: str = typer.Option(
        "0",
        "--seeds",
        help="Comma-separated seeds, e.g. 0,1,2,3,4. Affects the validation split only.",
    ),
    raw_dir: Path = typer.Option(Path("../data/raw"), help="The immutable raw layer."),
    processed_dir: Path = typer.Option(Path("../data/processed")),
    featurised_dir: Path = typer.Option(Path("../data/featurised")),
    drop_log: Path = typer.Option(Path("../data/logs/drops.csv")),
    val_fraction: float = typer.Option(0.1, help="Fraction of train_val held out for validation."),
    cv_folds: int = typer.Option(
        0,
        "--cv-folds",
        help="Also write K scaffold-disjoint cross-validation folds per seed, for model "
        "selection on small imbalanced endpoints. Each gets its own scaler and vocabulary. "
        "0 disables it. These never produce a reported score.",
    ),
) -> None:
    """Clean and featurise. Writes the processed and featurised layers, plus the drop log."""
    _configure_logging()
    import yaml

    from admet.data.prepare import prepare_dataset

    configs = Path(__file__).resolve().parents[2] / "configs"
    clean_cfg = yaml.safe_load((configs / "clean" / "default.yaml").read_text())
    featuriser_cfg = yaml.safe_load((configs / "featuriser" / "default.yaml").read_text())

    names = _endpoint_names(configs) if dataset == "all" else [dataset]
    tasks = _endpoint_tasks(configs)

    seed_list = [int(s) for s in seeds.split(",") if s.strip()]
    if not seed_list:
        raise typer.BadParameter("--seeds needs at least one seed")

    # Start from a fresh drop log: appending across runs would double-count every drop and make
    # the per-dataset arithmetic stop reconciling, which is the one thing the gate checks.
    if drop_log.exists() and dataset == "all":
        drop_log.unlink()

    # Cleaning is seed-independent, so only the first seed writes the drop log. Letting every seed
    # write it would record each drop five times over for a five-seed run and leave the gate
    # reporting 4,365 drops where there are 873.
    first_seed = seed_list[0]

    reports = []
    for name, seed in ((n, s) for n in names for s in seed_list):
        report = prepare_dataset(
            name,
            raw_dir=raw_dir,
            processed_dir=processed_dir,
            featurised_dir=featurised_dir,
            drop_log=drop_log,
            clean_cfg=clean_cfg,
            featuriser_cfg=featuriser_cfg,
            task=tasks.get(name, "regression"),
            seed=seed,
            val_fraction=val_fraction,
            write_drops=seed == first_seed,
        )
        reports.append(report)
        for fold in range(cv_folds):
            # Each CV fold is a complete fold: its own descriptor scaler, keep-mask and token
            # vocabulary, fitted on that fold's train side only. Reusing the seed-level
            # scaler would fit it on rows the fold then validates against.
            prepare_dataset(
                name,
                raw_dir=raw_dir,
                processed_dir=processed_dir,
                featurised_dir=featurised_dir,
                drop_log=drop_log,
                clean_cfg=clean_cfg,
                featuriser_cfg=featuriser_cfg,
                task=tasks.get(name, "regression"),
                seed=seed,
                val_fraction=val_fraction,
                write_drops=False,
                cv_folds=cv_folds,
                cv_fold=fold,
            )
        typer.echo(
            f"{report.dataset:34s} s{seed} {report.raw_rows:>6} raw -> "
            f"{report.cleaned_rows:>6} cleaned "
            f"({report.dropped:>3} dropped, {report.merged:>3} merged)  "
            f"train/val/test {report.train_rows}/{report.val_rows}/{report.test_rows}"
        )

    typer.echo("")
    typer.echo(f"Prepared {len(reports)} endpoint(s). Drop log: {drop_log}")
    if reports:
        typer.echo(f"Drop log hash: {reports[-1].drop_log_hash}")


@data_app.command("gate")
def data_gate(
    processed_dir: Path = typer.Option(Path("../data/processed")),
    drop_log: Path = typer.Option(Path("../data/logs/drops.csv")),
) -> None:
    """Run the phase 1 gate checks and exit non-zero on any failure.

    Non-zero matters: a gate that only prints is a gate that gets ignored once it is
    inconvenient, which is precisely when it is doing its job.
    """
    _configure_logging()
    import yaml

    from admet.eval.gates import format_results, gate_phase_one

    configs = Path(__file__).resolve().parents[2] / "configs"
    featuriser_cfg = yaml.safe_load((configs / "featuriser" / "default.yaml").read_text())

    results = gate_phase_one(
        config={"featuriser": featuriser_cfg},
        processed_dir=processed_dir,
        drop_log=drop_log,
        expected_datasets=len(_endpoint_names(configs)),
    )
    typer.echo(format_results(results))
    if any(not r.passed for r in results):
        raise typer.Exit(code=1)


# ── baseline ──────────────────────────────────────────────────────────────────────
@app.command("baseline")
def baseline(
    dataset: str = typer.Option("all", "--dataset", help="One endpoint name, or 'all'."),
    seeds: str = typer.Option("0,1,2,3,4", "--seeds", help="Comma-separated seeds."),
    trials: int = typer.Option(
        0, "--trials", help="Optuna trials per (endpoint, seed), against validation only. 0 = none."
    ),
    resume: bool = typer.Option(
        False,
        "--resume",
        help="Skip (endpoint, seed) pairs already in the results file. Off by default, because "
        "after a code change the existing rows describe different code.",
    ),
    featurised_dir: Path = typer.Option(Path("../data/featurised")),
    processed_dir: Path = typer.Option(Path("../data/processed")),
    results: Path = typer.Option(
        Path("results/baseline.parquet"),
        help="Committed record of the run (R-5). `results/` lives inside ml/, unlike data/.",
    ),
) -> None:
    """XGBoost on ECFP4 + descriptors, across all 22 endpoints. Built BEFORE any neural code."""
    _configure_logging()
    import yaml

    from admet.baselines.xgb import result_to_row, summarise, train_baseline, write_results

    configs = Path(__file__).resolve().parents[2] / "configs"
    names = _endpoint_names(configs) if dataset == "all" else [dataset]
    seed_list = [int(s) for s in seeds.split(",") if s.strip()]

    meta = {
        path.stem: yaml.safe_load(path.read_text()) for path in (configs / "data").glob("*.yaml")
    }

    already_done: set[tuple[str, int]] = set()
    if resume and results.exists():
        import pandas as pd

        existing = pd.read_parquet(results)
        already_done = {
            (str(row["dataset"]), int(row["seed"])) for row in existing.to_dict("records")
        }
        typer.echo(f"resuming: {len(already_done)} (endpoint, seed) pair(s) already recorded")

    for name in names:
        # Written once per endpoint rather than once at the end. A tuned sweep over 22 endpoints is
        # hours of compute, and `write_results` merges into any existing file (deduplicating on
        # dataset+seed, keeping the newest), so a crash at endpoint 20 costs one endpoint instead
        # of the whole run, and the sweep can be resumed by rerunning it.
        rows = []
        for seed in seed_list:
            if (name, seed) in already_done:
                typer.echo(f"{name:34s} s{seed}  skipped (already recorded)")
                continue
            entry = meta[name]
            result = train_baseline(
                name,
                seed=seed,
                task=entry["task"],
                metric=entry["metric"],
                featurised_dir=featurised_dir,
                processed_dir=processed_dir,
                n_trials=trials,
            )
            rows.append(result_to_row(result))
            typer.echo(
                f"{name:34s} s{seed}  {entry['metric']:>9s}  "
                f"val {result.val_score:8.4f}   test {result.test_score:8.4f}"
            )
        if rows:
            write_results(rows, results)

    typer.echo("")
    typer.echo(summarise(results).to_string(index=False))


# ── train ─────────────────────────────────────────────────────────────────────────
@train_app.command("model")
def train_model(
    dataset: str = typer.Option("all", "--dataset", help="One endpoint name, or 'all'."),
    seeds: str = typer.Option("0,1,2,3,4", "--seeds", help="Comma-separated seeds."),
    model: str = typer.Option("gnn", "--model", help="Config name under configs/model/."),
    stage1_dir: Path = typer.Option(
        None,
        "--stage1",
        help="Load stage-1 encoder weights from this directory; records the run as regime=stage1.",
    ),
    featurised_dir: Path = typer.Option(Path("../data/featurised")),
    processed_dir: Path = typer.Option(Path("../data/processed")),
    results: Path = typer.Option(Path("results/gnn.parquet")),
    checkpoint_dir: Path = typer.Option(Path("artifacts/checkpoints")),
    max_epochs: int = typer.Option(
        0, "--max-epochs", help="Override the trainer config. 0 keeps it."
    ),
    track: bool = typer.Option(True, "--track/--no-track", help="Log to MLflow."),
    resume: bool = typer.Option(
        False,
        "--resume",
        help="Skip (endpoint, seed) pairs already recorded. Off by default: after a config change "
        "the existing rows describe a different experiment.",
    ),
    smoke: bool = typer.Option(
        False, "--smoke", help="Two batches through train/val/test. Shapes and wiring only."
    ),
    cv_folds: int = typer.Option(
        0,
        "--cv-folds",
        help="Select the stopping epoch by K-fold cross-validation on train_val, then refit once "
        "and score that. For small imbalanced endpoints whose single validation fold is too "
        "small to select on. Needs `admet data prepare --cv-folds K` to have written the folds. "
        "The test set is still touched exactly once per seed. 0 disables it.",
    ),
) -> None:
    """Train one endpoint at one seed. Early stopping monitors validation, never test."""
    _configure_logging()
    import yaml

    from admet.training.loop import (
        result_to_row,
        summarise,
        train_one,
        train_with_cv_selection,
        write_results,
    )

    configs = Path(__file__).resolve().parents[2] / "configs"
    names = _endpoint_names(configs) if dataset == "all" else [dataset]
    seed_list = [int(s) for s in seeds.split(",") if s.strip()]

    model_cfg = yaml.safe_load((configs / "model" / f"{model}.yaml").read_text())
    trainer_cfg = yaml.safe_load((configs / "trainer" / "default.yaml").read_text())
    if max_epochs > 0:
        trainer_cfg["max_epochs"] = max_epochs
    if smoke:
        trainer_cfg["fast_dev_run"] = True

    tracking_uri = None
    if track and not smoke:
        tracking = yaml.safe_load((configs / "tracking" / "mlflow.yaml").read_text())
        tracking_uri = tracking["uri"]

    meta = {
        path.stem: yaml.safe_load(path.read_text()) for path in (configs / "data").glob("*.yaml")
    }

    already_done: set[tuple[str, int]] = set()
    if resume and results.exists():
        import pandas as pd

        existing = pd.read_parquet(results)
        # Keyed on the model too. Without it, once one configuration had filled
        # ablation.parquet every later configuration would skip all 110 runs as "already
        # recorded" and the grid would hold a single config while appearing complete.
        already_done = {
            (str(row["dataset"]), int(row["seed"]))
            for row in existing.to_dict("records")
            if str(row.get("model", model)) == model
        }
        typer.echo(
            f"resuming {model}: {len(already_done)} (endpoint, seed) pair(s) already recorded"
        )

    for name in names:
        rows = []
        for seed in seed_list:
            if (name, seed) in already_done:
                typer.echo(f"{name:34s} s{seed}  skipped (already recorded)")
                continue
            entry = meta[name]
            # Same arguments either way; the only difference is whether the stopping epoch comes
            # from one validation fold or from the median of K.
            train_fn = (
                train_one
                if cv_folds == 0
                else functools.partial(train_with_cv_selection, cv_folds=cv_folds)
            )
            result = train_fn(
                name,
                seed=seed,
                task=entry["task"],
                metric=entry["metric"],
                featurised_dir=featurised_dir,
                processed_dir=processed_dir,
                model_config=model_cfg,
                stage1_dir=stage1_dir,
                # The history, run record and predictions land beside the results file, so a
                # sweep writing ablation_gnn_scratch.parquet keeps its own capture in results/.
                results_dir=results.parent,
                trainer_config=trainer_cfg,
                tracking_uri=tracking_uri,
                checkpoint_dir=checkpoint_dir / name / f"seed{seed}",
            )
            rows.append(result_to_row(result))
            typer.echo(
                f"{name:34s} s{seed}  {entry['metric']:>9s}  "
                f"val {result.val_score:8.4f}   test {result.test_score:8.4f}   "
                f"({result.epochs_run} epochs)"
            )
        if not smoke and rows:
            # Written per endpoint, so a crash late in a long sweep costs one endpoint.
            write_results(rows, results)

    if not smoke:
        typer.echo("")
        typer.echo(summarise(results).to_string(index=False))


# ── eval ──────────────────────────────────────────────────────────────────────────
@eval_app.command("ablation")
def eval_ablation(
    results: Path = typer.Option(
        Path("results/ablation.parquet"), "--results", help="The grid's record, for progress."
    ),
    configs: Path = typer.Option(Path("configs"), "--configs", help="Config tree to enumerate."),
    seeds: str = typer.Option("0,1,2,3,4", "--seeds", help="Seeds the grid is defined over."),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print the commands for the missing cells and run nothing."
    ),
) -> None:
    """Report grid progress, and with --dry-run emit the commands that would finish it.

    This command does not train. Each cell of the grid is an ordinary `admet train model` run and
    `--resume` already skips completed (endpoint, seed, config) triples, so there is one training
    path and this is a reporter over it.

    It used to print a fixed block of shell with the configuration list hardcoded in the string,
    which is a second source of truth for what the grid contains and had already drifted. The
    configurations are now read from `configs/model/` and the endpoints from `configs/data/`, and
    what is missing is read from the record -- so "what is left to run" is derived rather than
    asserted (CLAUDE.md section 2, and the `--results`/`--dry-run` options exist so this is
    reachable from a test at all).
    """
    _configure_logging()
    import pandas as pd

    wanted_seeds = [int(value) for value in seeds.split(",") if value.strip()]
    endpoints = _endpoint_names(configs)
    if not endpoints:
        typer.echo(f"no endpoint configs under {configs / 'data'}")
        raise typer.Exit(code=1)

    # The grid's configurations are every model config except the architecture-sweep variants,
    # which are a separate diagnostic over three endpoints and not part of the 22-endpoint grid.
    # Matched exactly -- `gnn_h64`, `gnn_l2` -- and NOT by prefix: `gnn_l` as a prefix also
    # swallows `gnn_lstm`, which reported that configuration as 0/22 while it held 30 runs.
    variant = re.compile(r"^gnn_[hl]\d+$")
    models = sorted(
        path.stem for path in (configs / "model").glob("*.yaml") if not variant.match(path.stem)
    )
    if not models:
        typer.echo(f"no model configs under {configs / 'model'}")
        raise typer.Exit(code=1)

    done: set[tuple[str, str, int]] = set()
    if results.exists():
        frame = pd.read_parquet(results)
        # Column-wise through `tolist()` rather than `itertuples`: the latter's element types are
        # a wide union that defeats the int() narrowing, and this is clearer anyway.
        done = {
            (str(model_name), str(dataset_name), int(seed_value))
            for model_name, dataset_name, seed_value in zip(
                frame["model"].tolist(),
                frame["dataset"].tolist(),
                frame["seed"].tolist(),
                strict=True,
            )
        }

    total = len(models) * len(endpoints) * len(wanted_seeds)
    typer.echo(
        f"grid: {len(models)} configs x {len(endpoints)} endpoints x {len(wanted_seeds)} seeds"
    )
    typer.echo(f"record: {results}{'' if results.exists() else ' (absent)'}\n")
    typer.echo(f"{'config':<14}{'endpoints done':>16}{'runs done':>12}{'of':>8}")
    missing: list[tuple[str, str]] = []
    complete = 0
    for model in models:
        rows = [(d, s) for d in endpoints for s in wanted_seeds if (model, d, s) in done]
        complete += len(rows)
        # An endpoint counts as done only when EVERY requested seed is in the record. Counting
        # endpoints with any run at all printed "2 / 2 done" beside "2 outstanding".
        finished = {
            dataset
            for dataset in endpoints
            if all((model, dataset, seed) in done for seed in wanted_seeds)
        }
        missing.extend((model, dataset) for dataset in endpoints if dataset not in finished)
        per_config = len(endpoints) * len(wanted_seeds)
        typer.echo(
            f"{model:<14}{len(finished):>10} / {len(endpoints):<3}{len(rows):>12}{per_config:>8}"
        )

    typer.echo(f"\n{complete} of {total} runs complete ({100 * complete / total:.0f}%)")

    if dry_run:
        typer.echo("\nthe commands that would finish it:")
        for model in models:
            pending = sorted({dataset for config, dataset in missing if config == model})
            if not pending:
                continue
            typer.echo(
                f"  admet train model --model {model} --dataset all --seeds {seeds} "
                f"--resume --results {results}"
                f"    # {len(pending)} endpoint(s) outstanding"
            )
        typer.echo(
            "\n(`baseline` is the separate XGBoost control sweep: admet baseline --dataset all)"
            f"\nthen: admet eval plots --results {results}"
        )


@eval_app.command("plots")
def eval_plots(
    results: Path = typer.Option(
        Path("results/ablation.parquet"), "--results", help="Training record to draw from."
    ),
    comparison: Path = typer.Option(
        Path("results/leaderboard_comparison.csv"),
        "--comparison",
        help="Leaderboard comparison CSV, for the published-gap figure.",
    ),
    out_dir: Path = typer.Option(Path("results/figures"), "--out", help="Where figures go."),
    tracking_uri: str = typer.Option(
        "sqlite:///mlruns.db", "--tracking-uri", help="MLflow store, for loss curves."
    ),
    dataset: str = typer.Option("caco2_wang", "--dataset", help="Endpoint for the loss curves."),
    model: str = typer.Option("fusion_all", "--model", help="Config for gates and loss curves."),
    allow_missing: bool = typer.Option(
        False,
        "--allow-missing",
        help="Exit 0 even if a figure could not be drawn. Without it, a skipped figure "
        "fails the command -- see src/admet/training/artefacts.py for why.",
    ),
) -> None:
    """Draw the figures: loss curves, gate heatmap, ablation grid, published-gap."""
    _configure_logging()
    from admet.eval.plots import (
        plot_ablation_grid,
        plot_endpoint_comparison,
        plot_gate_heatmap,
        plot_loss_curves,
        read_loss_history,
    )

    written: list[Path] = []
    # Each figure is attempted independently: a record that does not yet hold gated runs should
    # still yield the grid and the curves rather than aborting the whole command.
    try:
        histories = read_loss_history(
            tracking_uri=tracking_uri, dataset=dataset, model=model, limit=6
        )
        if histories:
            written.append(
                plot_loss_curves(
                    histories,
                    out=out_dir / f"loss_{dataset}_{model}.png",
                    title=f"Loss · {dataset} · {model}",
                )
            )
        else:
            typer.echo(f"no completed runs for {dataset}/{model}; skipping loss curves")
    except (ValueError, FileNotFoundError, ImportError) as error:
        typer.echo(f"loss curves skipped: {error}")

    figures: list[tuple[str, Callable[[], Path]]] = [
        ("ablation grid", lambda: plot_ablation_grid(results, out=out_dir / "ablation_grid.png")),
        (
            "gate heatmap",
            lambda: plot_gate_heatmap(results, out=out_dir / "gate_heatmap.png", model=model),
        ),
        (
            "published gap",
            lambda: plot_endpoint_comparison(comparison, out=out_dir / "published_gap.png"),
        ),
    ]
    skipped: list[str] = []
    for name, draw in figures:
        try:
            written.append(draw())
        except (ValueError, FileNotFoundError, KeyError) as error:
            skipped.append(f"{name}: {error}")

    for path in written:
        typer.echo(f"wrote {path}")

    # Every figure that did render must exist on disk: returning a path is not evidence of a
    # file. `published_gap.png` was absent for weeks behind a `skipped:` line that scrolled
    # past with a zero exit status, so a skip now ends the command non-zero unless it is
    # explicitly allowed. A figure whose inputs do not exist yet is a real reason to skip --
    # hence the flag -- but it has to be asked for, not assumed.
    from admet.training.artefacts import check_artefacts

    check_artefacts(
        {f"the {p.stem} figure": p for p in written},
        context="admet eval figures",
    )
    if skipped:
        typer.echo("")
        for line in skipped:
            typer.echo(f"NOT DRAWN -- {line}")
        if not allow_missing:
            typer.echo(
                "\nRe-run with --allow-missing if these figures are genuinely not available "
                "yet (for example a gate heatmap before any fusion run)."
            )
            raise typer.Exit(1)


@eval_app.command("leaderboard")
def eval_leaderboard(
    results: Path = typer.Option(Path("results/baseline.parquet")),
    published: Path = typer.Option(Path("configs/leaderboard.yaml")),
    tolerance: float = typer.Option(
        0.15, "--tolerance", help="Allowed shortfall against the same-class published figure."
    ),
    out: Path = typer.Option(
        Path("results/leaderboard_comparison.csv"), help="Where to write the joined table."
    ),
) -> None:
    """Compare our results against the published TDC leaderboard. The phase 2 gate."""
    _configure_logging()
    from admet.eval.leaderboard import compare, format_comparison

    frame = compare(results, published_path=published, tolerance=tolerance)
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out, index=False)
    typer.echo(format_comparison(frame, tolerance=tolerance))
    typer.echo("")
    typer.echo(f"Wrote {out}")


@eval_app.command("applicability")
def eval_applicability(
    featurised_dir: Path = typer.Option(Path("../data/featurised"), "--featurised-dir"),
    processed_dir: Path = typer.Option(Path("../data/processed"), "--processed-dir"),
    out: Path = typer.Option(
        Path("artifacts/applicability.json"), "--out", help="Per-endpoint thresholds."
    ),
    seed: int = typer.Option(0, "--seed", help="Which fold to calibrate from."),
    sample: int = typer.Option(2000, "--sample", help="Molecules to sample per endpoint."),
    allow_missing: bool = typer.Option(
        False,
        "--allow-missing",
        help="Exit 0 even if some endpoints could not be calibrated. Without it, a skipped "
        "endpoint fails the command.",
    ),
) -> None:
    """Calibrate each endpoint's applicability-domain thresholds (ADR-0010).

    From the TRAINING fold only. Calibrating on test would be the same leak as fitting a scaler
    before splitting: the thresholds would know about the molecules they are meant to judge.
    """
    _configure_logging()
    import numpy as np

    from admet.data.prepare import load_fold
    from admet.eval.applicability import calibrate, save_thresholds
    from admet.training.artefacts import check_artefacts

    datasets = sorted(path.stem for path in processed_dir.glob("*.parquet"))
    thresholds: dict[str, dict[str, float]] = {}
    skipped: list[str] = []

    for dataset in datasets:
        try:
            fold = load_fold(
                dataset,
                split="train",
                featurised_dir=featurised_dir,
                processed_dir=processed_dir,
                seed=seed,
            )
            fingerprints = np.asarray(fold.fingerprints, dtype=np.uint8)
            thresholds[dataset] = calibrate(dataset, train_fingerprints=fingerprints, sample=sample)
        except (FileNotFoundError, ValueError) as error:
            # Reported, not swallowed: a silently missing endpoint becomes a served molecule with
            # no domain verdict at all, which looks like confidence.
            logging.getLogger(__name__).warning("%s skipped: %s", dataset, error)
            skipped.append(dataset)

    # Calibrating nothing must not look like calibrating everything. Writing `{}` here is worse
    # than writing nothing: `serve/app.py` warns only when the file is ABSENT, so an empty file
    # loads as zero thresholds while the service believes it has them, and every molecule is
    # served with no domain verdict and no warning. Found on 2026-12-26 by the CLI smoke tests,
    # the third command that session with the same shape of defect.
    if not thresholds:
        typer.echo(
            f"NOT WRITTEN -- no endpoint could be calibrated from {processed_dir} "
            f"and {featurised_dir}"
        )
        if skipped:
            typer.echo(f"skipped {len(skipped)}: {', '.join(skipped)}")
        raise typer.Exit(code=1)

    save_thresholds(thresholds, out)
    check_artefacts({"the applicability thresholds": out}, context="eval applicability")
    typer.echo(f"calibrated {len(thresholds)} endpoint(s) -> {out}")
    if skipped:
        typer.echo(f"skipped {len(skipped)}: {', '.join(skipped)}")
        if not allow_missing:
            raise typer.Exit(code=1)


@eval_app.command("report")
def eval_report(
    results: Path = typer.Option(Path("results/ablation.parquet"), "--results"),
    baseline: Path = typer.Option(Path("results/baseline.parquet"), "--baseline"),
    model: str = typer.Option(None, "--model", help="One configuration. Default: all present."),
    regime: str = typer.Option("scratch", "--regime"),
    out: Path = typer.Option(None, "--out", help="Write markdown here instead of stdout."),
) -> None:
    """Regenerate tables from the committed records. Never edited by hand (R-6)."""
    _configure_logging()
    from admet.eval.report import compare_to_baseline, gate_table, markdown_table

    if not results.exists():
        typer.echo(f"no training record at {results}; nothing to report yet")
        raise typer.Exit(code=1)

    from admet.eval.report import read_runs

    frame = read_runs(results)
    models = [model] if model else sorted(frame["model"].unique())

    sections: list[str] = []
    for name in models:
        comparison = compare_to_baseline(results, baseline, model=name, regime=regime)
        sections.append(markdown_table(comparison, title=f"{name} ({regime}) vs XGBoost control"))
        sections.append("")

    gates = gate_table(results, model=model or "fusion_all")
    sections.extend([gates, ""])

    text = "\n".join(sections)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        typer.echo(f"wrote {out}")
    else:
        typer.echo(text)


# ── feasibility ───────────────────────────────────────────────────────────────────
@feasibility_app.command("data")
def feasibility_data(
    raw: Path = typer.Option(Path("../data/uspto/raw"), "--raw", help="Directory with the CSV."),
    out: Path = typer.Option(Path("../data/uspto/reactions.parquet"), "--out"),
    drop_log: Path = typer.Option(Path("../data/logs/uspto_drops.csv"), "--drop-log"),
    split_rule: str = typer.Option(
        "canonical",
        "--split-rule",
        help=(
            "canonical: reproduce the published USPTO-50k partition, so top-k is comparable "
            "with papers. product_hash: this project's stricter rule, no product spanning "
            "train and test, not comparable with anything published."
        ),
    ),
) -> None:
    """Parse USPTO-50k into (product, reactants) pairs (13-FEASIBILITY section 3).

    Atom mapping is stripped, >2-reactant and overlong reactions dropped, duplicates removed.
    The split comes from `--split-rule`; see `load_uspto` for the trade-off between the two.
    """
    _configure_logging()
    from admet.feasibility.data import load_uspto, write_processed

    write_processed(load_uspto(raw, drop_log=drop_log, split_rule=split_rule), out)


@feasibility_app.command("train")
def feasibility_train(
    reactions: Path = typer.Option(Path("../data/uspto/reactions.parquet"), "--reactions"),
    out_dir: Path = typer.Option(Path("artifacts/feasibility"), "--out-dir"),
    seed: int = typer.Option(0, "--seed"),
    max_epochs: int = typer.Option(100, "--max-epochs"),
    batch_size: int = typer.Option(64, "--batch-size"),
    hidden_size: int = typer.Option(512, "--hidden-size"),
    limit_train_batches: float = typer.Option(
        0.0, "--limit-train-batches", help="Fraction, for a smoke run. 0 means all."
    ),
) -> None:
    """Train the retrosynthesis seq2seq on USPTO-50k. A real task, not SAscore regression."""
    _configure_logging()
    from admet.feasibility.train import train_retrosynthesis

    card = train_retrosynthesis(
        reactions,
        out_dir,
        seed=seed,
        max_epochs=max_epochs,
        batch_size=batch_size,
        hidden_size=hidden_size,
        limit_train_batches=limit_train_batches or None,
    )
    typer.echo(f"{card.parameters / 1e6:.1f}M parameters, {card.epochs_run} epochs")
    typer.echo(f"card written under {out_dir}")


@feasibility_app.command("evaluate")
def feasibility_evaluate(
    checkpoint: Path = typer.Option(..., "--checkpoint", help="A trained retro checkpoint."),
    vocab_path: Path = typer.Option(..., "--vocab", help="vocab.json written beside it."),
    reactions: Path = typer.Option(Path("../data/uspto/reactions.parquet"), "--reactions"),
    split: str = typer.Option("test", "--split"),
    width: int = typer.Option(10, "--width"),
    limit: int = typer.Option(500, "--limit", help="Products to decode. 0 means all."),
    out: Path = typer.Option(
        Path("results/feasibility_topk.parquet"),
        "--out",
        help="Where the result row is written. A terminal buffer is not a result.",
    ),
    building_blocks: Path = typer.Option(
        None,
        "--building-blocks",
        help=(
            "Catalogue for the `feasible` bucket. Without one nothing is purchasable and every "
            "parsing candidate is `one_step_short` by construction."
        ),
    ),
    exclude_products: Path = typer.Option(
        None,
        "--exclude-products",
        help=(
            "A one-column file of product SMILES to drop before decoding -- the contaminated "
            "products under the canonical partition. See docs/13-FEASIBILITY.md."
        ),
    ),
    label: str = typer.Option("", "--label", help="A name for this row, e.g. the split rule."),
) -> None:
    """Beam-decode and report top-k, the invalid-SMILES rate and the three-way verdict.

    Exits non-zero if the decode produced nothing: an all-zero top-k over zero examples is an
    absence of a measurement, not a score of zero (CLAUDE.md section 7b).
    """
    _configure_logging()
    import pandas as pd

    from admet.feasibility.building_blocks import load_building_blocks
    from admet.feasibility.eval import EmptyDecodeError
    from admet.feasibility.lit_module import RetrosynthesisModule
    from admet.feasibility.train import evaluate_retrosynthesis
    from admet.feasibility.vocab import ReactionVocab
    from admet.training.artefacts import check_artefacts
    from admet.training.loop import git_sha

    catalogue: frozenset[str] | None = None
    if building_blocks is not None:
        catalogue = load_building_blocks(building_blocks)

    excluded: frozenset[str] | None = None
    if exclude_products is not None:
        if exclude_products.suffix == ".parquet":
            excluded = frozenset(str(v) for v in pd.read_parquet(exclude_products)["product"])
        else:
            excluded = frozenset(
                stripped
                for line in exclude_products.read_text(encoding="utf-8").splitlines()
                if (stripped := line.strip())
            )
        typer.echo(f"excluding {len(excluded)} contaminated product(s)")

    vocabulary = ReactionVocab.load(vocab_path)
    module = RetrosynthesisModule.load_from_checkpoint(checkpoint, vocab=vocabulary)
    try:
        metrics = evaluate_retrosynthesis(
            module,
            reactions,
            split=split,
            width=width,
            limit=limit or None,
            building_blocks=catalogue,
            catalogue_name=str(building_blocks) if building_blocks else None,
            exclude_products=excluded,
        )
    except EmptyDecodeError as exc:
        # No result file is written. Whatever waits on it keeps waiting, rather than proceeding
        # over a structurally empty artefact that looks like a measurement.
        typer.echo(f"decode produced nothing usable: {exc}", err=True)
        raise typer.Exit(code=1) from None

    row = {
        "label": label or split,
        "split": split,
        "width": width,
        "checkpoint": str(checkpoint),
        "reactions": str(reactions),
        "n_excluded": len(excluded) if excluded else 0,
        "git_sha": git_sha(),
        **metrics.as_dict(),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame([row])
    if out.is_file():
        frame = pd.concat([pd.read_parquet(out), frame], ignore_index=True)
    frame.to_parquet(out, index=False)

    # The artefact, not the exit status. A parquet with no rows is as absent as no file.
    check_artefacts({"the top-k result row": out}, context=f"admet feasibility evaluate {split}")
    if pd.read_parquet(out).empty:
        typer.echo(f"{out} was written with no rows", err=True)
        raise typer.Exit(code=1)

    typer.echo(str(metrics))
    typer.echo(f"wrote {out} ({len(frame)} row(s))")


# ── export ────────────────────────────────────────────────────────────────────────
@stage1_app.command("corpus")
def stage1_corpus(
    raw: Path = typer.Option(
        Path("../data/zinc/raw/250k_rndm_zinc_drugs_clean_3.csv"),
        "--raw",
        help="The downloaded ZINC-250k CSV.",
    ),
    processed_dir: Path = typer.Option(
        Path("../data/processed"), "--processed-dir", help="Cleaned TDC endpoints, for the check."
    ),
    out: Path = typer.Option(
        Path("../data/zinc/corpus.parquet"), "--out", help="Where the corpus is written."
    ),
    limit: int = typer.Option(0, "--limit", help="Cap the molecule count. 0 means all."),
) -> None:
    """Build the stage-1 corpus: canonicalise, deduplicate, exclude TDC test molecules.

    Structures only. The distributed file's logP, qed and SAS columns are dropped by name --
    they are RDKit functions of the molecule and may never become a label (CLAUDE.md section 1).
    """
    _configure_logging()
    from admet.data.zinc import build_corpus

    frame = build_corpus(
        raw_path=raw,
        processed_dir=processed_dir,
        out_path=out,
        limit=limit or None,
    )
    typer.echo(f"{len(frame)} molecules written to {out}")


@stage1_app.command("train")
def stage1_train(
    objective: str = typer.Option(..., "--objective", help="One of: gnn, lstm, cnn."),
    corpus: Path = typer.Option(
        Path("../data/zinc/corpus.parquet"), "--corpus", help="Stage-1 corpus."
    ),
    out_dir: Path = typer.Option(
        Path("artifacts/stage1"), "--out", help="Where the checkpoint and card are written."
    ),
    epochs: int = typer.Option(10, "--epochs"),
    batch_size: int = typer.Option(64, "--batch-size"),
    limit: int = typer.Option(0, "--limit", help="Cap the corpus. 0 means all."),
    num_workers: int = typer.Option(4, "--num-workers"),
    image_size: int = typer.Option(224, "--image-size", help="Render size for the cnn objective."),
    seed: int = typer.Option(0, "--seed"),
) -> None:
    """Train one stage-1 objective. Our code, our GPU, our checkpoint (ADR-0014)."""
    _configure_logging()
    from admet.stage1.train import train_stage1

    card = train_stage1(
        objective,
        corpus=corpus,
        out_dir=out_dir,
        limit=limit or None,
        epochs=epochs,
        batch_size=batch_size,
        num_workers=num_workers,
        image_size=image_size,
        seed=seed,
    )
    typer.echo(
        f"{card.objective}: best val loss {card.best_val_loss:.4f} over {card.epochs} epoch(s)"
    )
    typer.echo(f"checkpoint {card.checkpoint}")


@app.command("export")
def export(
    version: str = typer.Option(..., "--version", help="Semantic version, e.g. v1.0.0"),
    results: Path = typer.Option(
        Path("results/ablation.parquet"), "--results", help="Training record to select from."
    ),
    baseline: Path = typer.Option(
        Path("results/baseline.parquet"), "--baseline", help="XGBoost control, for the card."
    ),
    releases_dir: Path = typer.Option(Path("artifacts/releases"), "--releases"),
    checkpoint_dir: Path = typer.Option(Path("artifacts/checkpoints"), "--checkpoints"),
    model: str = typer.Option(
        None, "--model", help="Fix one configuration. Default: best per endpoint."
    ),
    regime: str = typer.Option("scratch", "--regime", help="scratch or stage1."),
    no_weights: bool = typer.Option(
        False, "--no-weights", help="Write the card only, without copying checkpoints."
    ),
) -> None:
    """Cut a release the serving layer can load (14-MODEL-ARTIFACTS).

    Selects the MEDIAN seed per endpoint, not the best: picking the best would be selecting on
    the test set. The card records mean and standard deviation across all seeds, and the XGBoost
    score beside every metric, so a loss cannot be left out of the summary.
    """
    _configure_logging()
    from admet.release.export import export_release

    card = export_release(
        version,
        results=results,
        releases_dir=releases_dir,
        checkpoint_dir=checkpoint_dir,
        baseline=baseline if baseline.exists() else None,
        model=model,
        regime=regime,
        copy_weights=not no_weights,
    )
    typer.echo(f"wrote {card}")


@feasibility_app.command("plots")
def feasibility_plots(
    metrics: Path = typer.Option(
        Path("artifacts/feasibility_canonical/logs/version_0/metrics.csv"),
        "--metrics",
        help="Per-epoch CSVLogger output for the training curve.",
    ),
    card: Path = typer.Option(
        Path("artifacts/feasibility_canonical/retro_card.json"),
        "--card",
        help="Run card, for the selected epoch marker.",
    ),
    results: Path = typer.Option(
        Path("results/feasibility_topk.parquet"), "--results", help="Top-k result rows."
    ),
    baselines: Path = typer.Option(
        Path("results/uspto50k_published_baselines.json"),
        "--baselines",
        help="Published figures, extracted locally from each paper.",
    ),
    audit: Path = typer.Option(
        Path("results/beam_fragment_audit.json"),
        "--audit",
        help="Ranking-versus-truncation audit of the residual single-fragment predictions.",
    ),
    ceiling: Path = typer.Option(
        Path("results/catalogue_ceiling.json"),
        "--ceiling",
        help="Whether the `feasible` bucket is reachable for a perfect prediction.",
    ),
    out_dir: Path = typer.Option(Path("results/figures"), "--out", help="Where figures go."),
    allow_missing: bool = typer.Option(
        False,
        "--allow-missing",
        help="Exit 0 even if a figure could not be drawn. Without it a skipped figure fails the "
        "command, because a plotting run that silently draws nothing is the failure mode "
        "CLAUDE.md §7b exists for.",
    ),
) -> None:
    """Draw the feasibility figures: training curve, top-k against published, beam fix, verdict.

    Every figure reads a committed record rather than a number written into the plotting code, so
    R-6 holds for figures as for tables. matplotlib creates a file before writing it, so a
    zero-byte figure counts as missing -- `check_artefacts` is what enforces that here, not the
    exit status of `savefig`.
    """

    from admet.eval import plots
    from admet.training.artefacts import check_artefacts

    out_dir.mkdir(parents=True, exist_ok=True)
    drawn: dict[str, Path] = {}
    skipped: list[str] = []

    jobs: list[tuple[str, Path, Callable[[Path], Path]]] = [
        (
            "the training curve",
            out_dir / "feasibility_training.png",
            lambda target: plots.plot_feasibility_training(metrics, out=target, card=card),
        ),
        (
            "top-k against published baselines",
            out_dir / "feasibility_topk.png",
            lambda target: plots.plot_feasibility_topk(results, baselines, out=target),
        ),
        (
            "the beam-termination fix",
            out_dir / "feasibility_beam_fix.png",
            lambda target: plots.plot_feasibility_beam_fix(audit, out=target),
        ),
        (
            "the verdict distribution and catalogue ceiling",
            out_dir / "feasibility_verdict.png",
            lambda target: plots.plot_feasibility_verdict(results, ceiling, out=target),
        ),
    ]

    for description, target, draw in jobs:
        try:
            draw(target)
        except (FileNotFoundError, ValueError, KeyError) as exc:
            typer.echo(f"skipped {description}: {exc}", err=True)
            skipped.append(description)
            continue
        drawn[description] = target

    if drawn:
        check_artefacts(drawn, context="admet feasibility plots")
    for description, target in drawn.items():
        typer.echo(f"wrote {target} ({description})")

    if skipped and not allow_missing:
        typer.echo(
            f"\n{len(skipped)} figure(s) could not be drawn: {', '.join(skipped)}.\n"
            "Pass --allow-missing to accept that, or supply the missing record. A plotting "
            "command that exits 0 having drawn nothing is the third zero-work success.",
            err=True,
        )
        raise typer.Exit(code=1)
    if not drawn:
        typer.echo("no figures were drawn at all", err=True)
        raise typer.Exit(code=1)


# THE GUARD STAYS LAST IN THIS FILE, and that is load-bearing rather than stylistic.
#
# Under `python -m admet.cli` the module executes top to bottom, so `app()` runs at the point
# this guard sits. Anything defined BELOW it -- a @*_app.command appended to the end of the
# file, which is the natural place to add one -- is never registered on that entry point, and
# the command reports `No such command`. The console script does not show this: it imports the
# module fully and then calls `app()`, so every command is present and the bug is invisible.
#
# `feasibility plots` was added below the guard on 2026-12-29 and worked perfectly via
# `admet feasibility plots` while being unreachable via `python -m`. CLAUDE.md §7 lists the
# missing guard as one of the six things that never ran; this is its mirror image, and the
# subprocess test is what caught it (tests/test_feasibility_plots.py).

if __name__ == "__main__":  # pragma: no cover - exercised by `python -m admet.cli`
    # Without this, `python -m admet.cli eval leaderboard ...` imports the module, runs nothing
    # and exits 0 -- a plausible invocation that silently succeeds while doing no work. Found on
    # 2026-12-26 when a regenerated comparison table turned out not to have been regenerated.
    app()
