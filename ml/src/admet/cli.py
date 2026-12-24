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

import logging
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

app.add_typer(data_app, name="data")
app.add_typer(train_app, name="train")
app.add_typer(eval_app, name="eval")
app.add_typer(feasibility_app, name="feasibility")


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
def data_prepare() -> None:
    """Clean and featurise. Writes the processed and featurised layers, plus the drop log."""
    raise NotImplementedError


@data_app.command("gate")
def data_gate() -> None:
    """Run the phase 1 gate checks and exit non-zero on any failure.

    Non-zero matters: a gate that only prints is a gate that gets ignored once it is
    inconvenient, which is precisely when it is doing its job.
    """
    raise NotImplementedError


# ── baseline ──────────────────────────────────────────────────────────────────────
@app.command("baseline")
def baseline() -> None:
    """XGBoost on ECFP4 + descriptors, across all 22 endpoints. Built BEFORE any neural code."""
    raise NotImplementedError


# ── train ─────────────────────────────────────────────────────────────────────────
@train_app.command("model")
def train_model() -> None:
    """Train one endpoint at one seed. Early stopping monitors validation, never test."""
    raise NotImplementedError


# ── eval ──────────────────────────────────────────────────────────────────────────
@eval_app.command("ablation")
def eval_ablation() -> None:
    """Run or resume the 550-run grid. A completed (dataset, config, seed) triple is skipped."""
    raise NotImplementedError


@eval_app.command("report")
def eval_report() -> None:
    """Regenerate figures and tables. Never edited by hand (R-6)."""
    raise NotImplementedError


# ── feasibility ───────────────────────────────────────────────────────────────────
@feasibility_app.command("train")
def feasibility_train() -> None:
    """Train the retrosynthesis seq2seq on USPTO-50k. A real task, not SAscore regression."""
    raise NotImplementedError


# ── export ────────────────────────────────────────────────────────────────────────
@app.command("export")
def export(version: str = typer.Option(..., help="Semantic version, e.g. 1.2.0")) -> None:
    """Assemble a servable artefact directory and its model card. No card, no export."""
    raise NotImplementedError


if __name__ == "__main__":
    app()
