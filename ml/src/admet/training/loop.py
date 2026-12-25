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

import json
import logging
import re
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
    regime: str = field(default="scratch")
    """`scratch` or `stage1` -- the second axis of the ablation grid (06-EVALUATION section 4a)."""
    gates: str = field(default="{}")
    """Mean test-set gate value per path, as JSON. Empty for a single-path configuration."""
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
    # The config's own name, kept rather than discarded: it labels the row in
    # ablation.parquet and the MLflow run. Hardcoding "gnn" here would mislabel every cell of
    # the 1,320-run grid as the GNN configuration.
    model_name = str(model_cfg.pop("name", "gnn"))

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
        vocab_size=data.vocab_size,
        descriptor_dim=data.descriptor_dim,
        fingerprint_dim=data.fingerprint_dim,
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
            # Per model config, so the six ablation configurations cannot collide with one
            # another's checkpoints -- which is what produced the `-v1` suffixes above.
            dirpath=str(Path(checkpoint_dir) / model_name) if checkpoint_dir else None,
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
            tags={
                "dataset": dataset,
                "seed": str(seed),
                "git_sha": git_sha(),
                "model": model_name,
            },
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
        # Parsed with a digit match, not a bare split: Lightning appends `-v1`, `-v2` ... when a
        # checkpoint filename already exists, so the stem can end `epoch=022-v1` and int() on that
        # raises mid-sweep. It aborted a 110-run GNN sweep after 6 runs.
        matched = re.search(r"epoch=(\d+)", Path(best_path).stem)
        best_epoch = int(matched.group(1)) if matched else -1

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
        model=model_name,
        branches=",".join(module.branches),
        git_sha=git_sha(),
        params=sum(p.numel() for p in module.parameters()),
        # Averaged over the test set by the module. This is the project's interesting
        # output: which representation each ADMET property actually depends on.
        gates=json.dumps(module.test_gates),
        config=repr(dict(sorted(model_cfg.items()))),
    )


def result_to_row(result: TrainResult) -> dict[str, Any]:
    """Flatten for the Parquet record."""
    return dict(vars(result))


#: What makes a row unique. `model` and `regime` are part of the key, not just labels: without
#: them, writing the `gnn+lstm` configuration into ablation.parquet would delete the `gnn` rows it
#: is meant to be compared against, and the grid would silently hold only its last configuration.
IDENTITY_COLUMNS = ("dataset", "seed", "model", "regime")


def write_results(rows: list[dict[str, Any]], path: Path) -> None:
    """Merge into the existing record, the newest answer per identity winning."""
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    if path.exists():
        frame = pd.concat([pd.read_parquet(path), frame], ignore_index=True)
    # Older records predate `regime`; concat fills them with NaN, which would make every old row
    # its own identity. Filling restores the value they were actually produced under.
    for column in ("model", "regime"):
        if column in frame.columns:
            frame[column] = frame[column].fillna("scratch" if column == "regime" else "gnn")
    key = [column for column in IDENTITY_COLUMNS if column in frame.columns]
    frame = frame.drop_duplicates(subset=key, keep="last").reset_index(drop=True)
    frame.to_parquet(path, index=False)
    logger.info("wrote %d row(s) to %s (key: %s)", len(rows), path, ", ".join(key))


def summarise(path: Path) -> pd.DataFrame:
    """Mean and standard deviation across seeds, per endpoint."""
    frame = pd.read_parquet(path)
    by = ["dataset", "metric"]
    # Grouped by configuration too, when the record holds more than one, so an ablation file does
    # not average the GNN and the full fusion into a single meaningless mean.
    for column in ("model", "regime"):
        if column in frame.columns and not (frame[column] == frame[column].iloc[0]).all():
            by.append(column)
    grouped = (
        frame.groupby(by)["test_score"]
        .agg(["mean", "std", "count"])
        .reset_index()
        .rename(columns={"count": "seeds"})
    )
    grouped["std"] = grouped["std"].fillna(0.0)
    return grouped
