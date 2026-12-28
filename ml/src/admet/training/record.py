"""Three levels of result capture, written beside every run.

Nothing here changes what a model does. It changes what survives a run, which is the difference
between an analysis you can do offline and one that needs the whole grid retrained.

1. ``history.parquet`` -- one row per (run, epoch). Loss and metric for train AND validation,
   learning rate, gradient norm, wall time, and the gate value per branch. Per-epoch, never
   per-batch: 1,320 runs of batch-level scalars is bloat, and the epoch is the unit every
   question here is asked at.
2. ``runs.parquet`` -- one row per run, with ``git_sha`` and ``data_hash``. A result that cannot
   be traced to a commit and a dataset state is not a result.
3. ``predictions/<run_id>.parquet`` -- one row per molecule, at the best checkpoint, for
   validation and test. This is the level that is usually skipped and then regretted: without
   it, error analysis, seed ensembling, calibration curves and conformal prediction all mean
   retraining everything. With it they are offline work over a few megabytes.

Appended per run, so a sweep that dies halfway keeps what it already finished.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd
import torch
from lightning.pytorch.callbacks import Callback

if TYPE_CHECKING:  # pragma: no cover - typing only
    import lightning.pytorch as pl

logger = logging.getLogger(__name__)

HISTORY_COLUMNS = (
    "run_id",
    "dataset",
    "config",
    "regime",
    "seed",
    "epoch",
    "train_loss",
    "val_loss",
    "train_metric",
    "val_metric",
    "metric_name",
    "lr",
    "grad_norm",
    "epoch_time_s",
)


def data_hash(*paths: Path) -> str:
    """A stable digest of the featurised inputs a run consumed.

    Size and mtime, not contents: hashing 5.5 GB of Parquet on every run would cost more than
    the run. It catches a dataset rebuilt or swapped underneath a sweep, which is the failure
    this guards against.
    """
    digest = hashlib.sha256()
    for path in sorted(paths):
        for item in sorted(Path(path).rglob("*")) if Path(path).is_dir() else [Path(path)]:
            if item.is_file():
                stat = item.stat()
                digest.update(f"{item.name}:{stat.st_size}:{int(stat.st_mtime)}".encode())
    return digest.hexdigest()[:16]


def append_parquet(frame: pd.DataFrame, path: Path) -> None:
    """Append rows, creating the file when it is absent.

    Read-modify-write, so two processes writing one file would lose rows. The grid gives each
    configuration its own file for exactly that reason.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        frame = pd.concat([pd.read_parquet(path), frame], ignore_index=True)
    frame.to_parquet(path, index=False)


class RunRecorder(Callback):
    """Collects the per-epoch history of one run and appends it when the run ends."""

    def __init__(
        self,
        *,
        run_id: str,
        dataset: str,
        config: str,
        regime: str,
        seed: int,
        metric: str,
        history_path: Path,
    ) -> None:
        self.run_id = run_id
        self.dataset = dataset
        self.config = config
        self.regime = regime
        self.seed = seed
        self.metric = metric
        self.history_path = Path(history_path)
        self.rows: list[dict[str, Any]] = []
        self._epoch_start = 0.0
        self._grad_norm = float("nan")
        self.started = time.monotonic()

    def on_before_optimizer_step(
        self, trainer: pl.Trainer, module: pl.LightningModule, optimizer: Any
    ) -> None:
        """Gradient norm, taken at the only moment it exists.

        Lightning zeroes gradients with `set_to_none=True` straight after the step, so reading
        them at the end of an epoch returns zero for every parameter -- which is what the first
        version of this file recorded, and it looks exactly like a dead network.
        """
        del trainer, optimizer
        total = 0.0
        for parameter in module.parameters():
            if parameter.grad is not None:
                total += float(parameter.grad.detach().norm(2).item()) ** 2
        self._grad_norm = total**0.5

    def on_train_epoch_start(self, trainer: pl.Trainer, module: pl.LightningModule) -> None:
        del module
        # The previous epoch's row is harvested here rather than when that epoch ended.
        # Lightning runs the validation loop INSIDE the training epoch and calls a plain
        # callback's `on_train_epoch_end` BEFORE the LightningModule's, so at either of those
        # moments `train/<metric>` still holds the epoch before's value. Harvesting one epoch
        # late is the only point at which both this epoch's train and validation figures are
        # in `callback_metrics` together. `on_fit_end` collects the last one.
        self._harvest(trainer, epoch=int(trainer.current_epoch) - 1)
        self._epoch_start = time.monotonic()

    def on_fit_end(self, trainer: pl.Trainer, module: pl.LightningModule) -> None:
        del module
        self._harvest(trainer, epoch=int(trainer.current_epoch) - 1)

    def _harvest(self, trainer: pl.Trainer, *, epoch: int) -> None:
        if trainer.sanity_checking or epoch < 0:
            return
        if self.rows and self.rows[-1]["epoch"] == epoch:
            return
        logged = {key: float(value) for key, value in trainer.callback_metrics.items()}
        grad_norm = self._grad_norm
        learning_rates = [group["lr"] for group in trainer.optimizers[0].param_groups]
        row: dict[str, Any] = {
            "run_id": self.run_id,
            "dataset": self.dataset,
            "config": self.config,
            "regime": self.regime,
            "seed": self.seed,
            "epoch": epoch,
            "train_loss": logged.get("train/loss", float("nan")),
            "val_loss": logged.get("val/loss", float("nan")),
            "train_metric": logged.get(f"train/{self.metric}", float("nan")),
            "val_metric": logged.get(f"val/{self.metric}", float("nan")),
            "metric_name": self.metric,
            "lr": float(learning_rates[0]) if learning_rates else float("nan"),
            "grad_norm": grad_norm,
            "epoch_time_s": time.monotonic() - self._epoch_start,
        }
        # Gate values arrive as `gate/<path>`; kept per epoch so a branch closing during
        # training is visible, which its final value alone does not show.
        for key, value in logged.items():
            if key.startswith("gate/"):
                row[key.replace("/", "_")] = value
        self.rows.append(row)

    def flush(self) -> None:
        if not self.rows:
            return
        append_parquet(pd.DataFrame(self.rows), self.history_path)
        logger.info("history: %d epochs -> %s", len(self.rows), self.history_path)
        self.rows = []


def write_predictions(
    module: Any,
    datamodule: Any,
    *,
    run_id: str,
    out_dir: Path,
    trainer: Any,
    ckpt_path: str | None,
) -> Path | None:
    """One row per molecule, at the best checkpoint, for validation and test.

    Predicts with the SELECTED weights, not whatever `fit` left in memory -- the same
    `ckpt_path="best"` the reported score uses, so the predictions and the score agree.
    """
    frames: list[pd.DataFrame] = []
    for split, loader_name in (("val", "val_dataloader"), ("test", "test_dataloader")):
        loader = getattr(datamodule, loader_name)()
        if loader is None:
            continue
        outputs = trainer.predict(module, dataloaders=loader, ckpt_path=ckpt_path)
        if not outputs:
            continue
        logits = torch.cat([item["logits"] for item in outputs]).float().cpu().numpy().ravel()
        y_pred = torch.cat([item["y_pred"] for item in outputs]).float().cpu().numpy().ravel()
        y_true = torch.cat([item["y_true"] for item in outputs]).float().cpu().numpy().ravel()
        smiles = [s for item in outputs for s in item["smiles"]]
        frames.append(
            pd.DataFrame(
                {
                    "run_id": run_id,
                    "split": split,
                    "smiles": smiles,
                    "inchikey": [_inchikey(s) for s in smiles],
                    "y_true": y_true.astype(np.float64),
                    "y_pred": y_pred.astype(np.float64),
                    "y_logit": logits.astype(np.float64),
                }
            )
        )
    if not frames:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{run_id}.parquet"
    pd.concat(frames, ignore_index=True).to_parquet(path, index=False)
    logger.info("predictions -> %s", path)
    return path


def _inchikey(smiles: str) -> str:
    """A structure's identity, stable across SMILES spellings. Empty when RDKit refuses it."""
    from rdkit import Chem
    from rdkit.Chem import inchi

    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return ""
    try:
        return str(inchi.MolToInchiKey(mol))
    except Exception:  # RDKit raises a bare Exception when InChI generation fails
        return ""


#: Required on every row, whatever the model.
REQUIRED_FIELDS = ("git_sha", "data_hash", "run_id")

#: Required in addition when the run read cached MiniMol embeddings. Those vectors sit between
#: the model and the result: re-extracting them with a different minimol version, environment or
#: extraction code changes every downstream number, and without these three fields nothing in the
#: results says which extraction a row came from. Same discipline as `data_hash`, extended to
#: cover the new intermediate.
REQUIRED_MINIMOL_FIELDS = (
    "minimol_version",
    "minimol_extraction_sha",
    "minimol_embedding_sha256",
)


def write_run_record(record: dict[str, Any], path: Path) -> None:
    """One row per run, appended. `git_sha` and `data_hash` are mandatory.

    A run that used the MiniMol branch must additionally carry the embedding provenance; see
    :data:`REQUIRED_MINIMOL_FIELDS`.
    """
    missing = [key for key in REQUIRED_FIELDS if not record.get(key)]
    if missing:
        raise ValueError(
            f"a run record without {missing} is not traceable to a commit and a dataset state, "
            "and is therefore not a result"
        )
    if "minimol" in str(record.get("branches", "")).split(","):
        missing = [key for key in REQUIRED_MINIMOL_FIELDS if not record.get(key)]
        if missing:
            raise ValueError(
                f"a MiniMol run record without {missing} cannot say which extraction produced "
                "its embeddings, so its score cannot be compared with any other row"
            )
    flat = {k: (json.dumps(v) if isinstance(v, dict | list) else v) for k, v in record.items()}
    append_parquet(pd.DataFrame([flat]), path)
