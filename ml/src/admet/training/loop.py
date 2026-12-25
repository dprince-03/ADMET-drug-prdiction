"""Train one endpoint at one seed, and read the test fold exactly once at the end.

The ordering in :func:`train_one` is the protocol, not a preference:

1. Seed, before anything random happens (R-1).
2. Build the data module and the model.
3. Fit, with early stopping and checkpoint selection monitoring **validation**.
4. Reload the best **validation** checkpoint.
5. Only then, test.

Step 4 matters as much as step 5. Testing whatever happened to be in memory after `fit` returns
would report the last epoch, not the selected model, and would make early stopping decorative.
"""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from admet.eval.metrics import direction
from admet.seeding import seed_everything

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TrainResult:
    """One endpoint, one seed. The committed record of what happened (R-5)."""

    dataset: str
    seed: int
    task: str
    metric: str
    test_score: float
    val_score: float
    n_train: int
    n_val: int
    n_test: int
    epochs_run: int
    best_epoch: int
    model: str
    branches: str
    git_sha: str
    params: int
    config: str = field(default="{}")


def git_sha() -> str:
    """The commit a run came from. A result that cannot be traced to a commit is not a result (R-2).

    A dirty tree is tagged rather than refused, so exploratory runs record honestly instead of
    tempting anyone to commit noise just to launch one (`tracking/mlflow.yaml`).
    """
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError) as error:
        logger.warning("could not read git sha: %s", error)
        return "unknown"
    return f"{sha}-dirty" if dirty else sha


def train_one(
    dataset: str,
    *,
    seed: int,
    task: str,
    metric: str,
    featurised_dir: Path,
    processed_dir: Path,
    model_config: dict[str, Any] | None = None,
    trainer_config: dict[str, Any] | None = None,
    tracking_uri: str | None = None,
    experiment: str = "admet",
    checkpoint_dir: Path | None = None,
) -> TrainResult:
    """Train and evaluate one endpoint at one seed."""
    import lightning as L
    from lightning.pytorch.callbacks import EarlyStopping, ModelCheckpoint

    from admet.data.datamodule import AdmetDataModule
    from admet.featurisers.graph import edge_feature_dim, node_feature_dim
    from admet.models.lit_module import AdmetLitModule

    trainer_cfg = dict(trainer_config or {})
    model_cfg = dict(model_config or {})
    model_cfg.pop("name", None)

    seed_everything(seed, deterministic=bool(trainer_cfg.get("deterministic", True)))

    data = AdmetDataModule(
        dataset,
        featurised_dir=featurised_dir,
        processed_dir=processed_dir,
        seed=seed,
        batch_size=int(trainer_cfg.get("batch_size", 64)),
        num_workers=int(trainer_cfg.get("num_workers", 0)),
        task=task,
    )
    data.setup()

    module = AdmetLitModule(
        dataset=dataset,
        task=task,
        metric=metric,
        # Read from the featuriser, never from a config literal: a hand-copied width that disagrees
        # with the featurised layer trains happily and reports wrong numbers.
        node_dim=node_feature_dim(),
        edge_dim=edge_feature_dim(),
        # Fitted on the train fold inside the data module, carried here so the module can report
        # metrics in the endpoint's own units.
        target_mean=data.target_scaler.mean,
        target_std=data.target_scaler.std,
        **model_cfg,
    )

    monitor = f"val/{metric}"
    mode = "min" if direction(metric) == "minimise" else "max"
    callbacks: list[Any] = []
    if trainer_cfg.get("early_stopping", True):
        callbacks.append(
            EarlyStopping(
                monitor=monitor,
                mode=mode,
                patience=int(trainer_cfg.get("patience", 20)),
                min_delta=float(trainer_cfg.get("min_delta", 0.0)),
            )
        )

    checkpoint: ModelCheckpoint | None = None
    if trainer_cfg.get("checkpoint", True):
        checkpoint = ModelCheckpoint(
            dirpath=str(checkpoint_dir) if checkpoint_dir else None,
            monitor=monitor,
            mode=mode,
            save_top_k=int(trainer_cfg.get("save_top_k", 1)),
            filename=f"{dataset}-seed{seed}-{{epoch:03d}}",
        )
        callbacks.append(checkpoint)

    logger_backend: Any = False
    if tracking_uri:
        from lightning.pytorch.loggers import MLFlowLogger

        logger_backend = MLFlowLogger(
            experiment_name=experiment,
            tracking_uri=tracking_uri,
            run_name=f"{dataset}-seed{seed}",
            tags={"dataset": dataset, "seed": str(seed), "git_sha": git_sha(), "model": "gnn"},
        )

    trainer = L.Trainer(
        max_epochs=int(trainer_cfg.get("max_epochs", 100)),
        accelerator=str(trainer_cfg.get("accelerator", "auto")),
        devices=trainer_cfg.get("devices", 1),
        precision=trainer_cfg.get("precision", 32),
        deterministic=False,  # seed_everything already set warn_only determinism
        gradient_clip_val=float(trainer_cfg.get("gradient_clip_val", 5.0)),
        callbacks=callbacks,
        logger=logger_backend,
        fast_dev_run=bool(trainer_cfg.get("fast_dev_run", False)),
        enable_progress_bar=bool(trainer_cfg.get("progress_bar", False)),
        log_every_n_steps=10,
    )

    trainer.fit(module, datamodule=data)

    val_score = float(trainer.callback_metrics.get(monitor, float("nan")))
    best_epoch = -1
    best_path = ""
    if checkpoint is not None and checkpoint.best_model_path:
        best_path = checkpoint.best_model_path
        best_epoch = int(Path(best_path).stem.split("epoch=")[-1]) if "epoch=" in best_path else -1

    # Test the SELECTED model, not whatever fit() left in memory. `ckpt_path="best"` reloads the
    # best-validation checkpoint; without it early stopping would be decorative and the reported
    # number would describe the last epoch.
    trainer.test(
        module,
        datamodule=data,
        ckpt_path="best" if best_path else None,
        verbose=False,
    )
    test_score = float(module.test_metrics.get(metric, float("nan")))

    return TrainResult(
        dataset=dataset,
        seed=seed,
        task=task,
        metric=metric,
        test_score=test_score,
        val_score=val_score,
        n_train=data.size("train"),
        n_val=data.size("val"),
        n_test=data.size("test"),
        epochs_run=int(trainer.current_epoch),
        best_epoch=best_epoch,
        model="gnn",
        branches=",".join(module.branches),
        git_sha=git_sha(),
        params=sum(p.numel() for p in module.parameters()),
        config=repr(dict(sorted(model_cfg.items()))),
    )


def result_to_row(result: TrainResult) -> dict[str, Any]:
    """Flatten for the Parquet record."""
    return dict(vars(result))


def write_results(rows: list[dict[str, Any]], path: Path) -> None:
    """Merge into the existing record, newest answer per (dataset, seed) winning."""
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    if path.exists():
        frame = pd.concat([pd.read_parquet(path), frame], ignore_index=True)
    frame = frame.drop_duplicates(subset=["dataset", "seed"], keep="last").reset_index(drop=True)
    frame.to_parquet(path, index=False)
    logger.info("wrote %d row(s) to %s", len(rows), path)


def summarise(path: Path) -> pd.DataFrame:
    """Mean and standard deviation across seeds, per endpoint."""
    frame = pd.read_parquet(path)
    grouped = (
        frame.groupby(["dataset", "metric"])["test_score"]
        .agg(["mean", "std", "count"])
        .reset_index()
        .rename(columns={"count": "seeds"})
    )
    grouped["std"] = grouped["std"].fillna(0.0)
    return grouped
