"""The LightningModule. Assembles branches, gate, trunk and heads from config.

Turning a branch off is a config change, not a code change:
``admet train model model=fusion_all model.branches='[gnn,cnn]'``.
"""

from __future__ import annotations

import logging
from typing import Any

import lightning as L
import numpy as np
import numpy.typing as npt
import torch

from admet.eval.metrics import direction, score
from admet.models.gnn import GINEEncoder
from admet.models.heads import EndpointHead, masked_loss

logger = logging.getLogger(__name__)

#: Branches this module knows how to build. Phase 3 ships `gnn` only; `sequence` and `cnn` arrive in
#: phase 4 and are rejected here rather than silently ignored, so a config asking for a branch that
#: does not exist fails at construction instead of training a quietly smaller model.
IMPLEMENTED_BRANCHES = ("gnn",)


class AdmetLitModule(L.LightningModule):
    """Early stopping and model selection monitor VALIDATION, never test (CLAUDE.md section 5).

    The guarantee is structural rather than a matter of discipline. `test_step` accumulates
    predictions and computes nothing; the test metric is produced in `on_test_epoch_end` and stored
    on `test_metrics`. No Lightning callback -- not early stopping, not checkpointing -- can monitor
    a value that does not exist until the test epoch has already finished.
    """

    def __init__(
        self,
        *,
        dataset: str,
        task: str,
        metric: str,
        node_dim: int,
        edge_dim: int,
        branches: tuple[str, ...] = ("gnn",),
        gnn_layers: int = 5,
        gnn_hidden: int = 300,
        gnn_out: int = 256,
        gnn_dropout: float = 0.2,
        head_hidden: int = 128,
        head_dropout: float = 0.1,
        learning_rate: float = 1e-3,
        weight_decay: float = 0.0,
        scheduler_patience: int = 5,
        target_mean: float = 0.0,
        target_std: float = 1.0,
    ) -> None:
        super().__init__()
        unknown = [branch for branch in branches if branch not in IMPLEMENTED_BRANCHES]
        if unknown:
            raise ValueError(
                f"branch(es) {unknown} are not implemented yet; available: "
                f"{list(IMPLEMENTED_BRANCHES)}. Phase 3 is GNN-only."
            )
        if not branches:
            raise ValueError("at least one branch is required")

        # Recorded in the checkpoint and in MLflow, so a run can be rebuilt from its own record.
        self.save_hyperparameters()

        self.dataset = dataset
        self.task = task
        self.metric = metric
        self.branches = tuple(branches)

        self.gnn = GINEEncoder(
            node_dim=node_dim,
            edge_dim=edge_dim,
            layers=gnn_layers,
            hidden=gnn_hidden,
            out_dim=gnn_out,
            dropout=gnn_dropout,
        )
        self.head = EndpointHead(
            in_dim=gnn_out, task=task, hidden=head_hidden, dropout=head_dropout
        )

        self.learning_rate = learning_rate
        self.weight_decay = weight_decay
        self.scheduler_patience = scheduler_patience
        # The train-fold target standardisation, so reported metrics come back in the endpoint's
        # own units. A val/MAE computed on standardised targets is not comparable with anything.
        self.target_mean = target_mean
        self.target_std = target_std

        # Buffers for epoch-level metrics. Lightning's `log` cannot compute AUROC, which needs the
        # whole epoch's predictions ranked together rather than a mean of per-batch values.
        self._val_buffer: list[tuple[torch.Tensor, torch.Tensor, torch.Tensor]] = []
        self._test_buffer: list[tuple[torch.Tensor, torch.Tensor, torch.Tensor]] = []
        self.test_metrics: dict[str, float] = {}

    def forward(self, batch: Any) -> torch.Tensor:
        output: torch.Tensor = self.head(self.gnn(batch))
        return output

    def _step(self, batch: Any) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        prediction = self(batch)
        target = batch.y.to(prediction.dtype)
        mask = batch.label_mask
        loss = masked_loss(prediction, target, mask, task=self.task)
        return loss, prediction, target, mask

    def training_step(self, batch: Any, batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        loss, _, _, _ = self._step(batch)
        self.log("train/loss", loss, batch_size=batch.num_graphs, prog_bar=True)
        return loss

    def validation_step(self, batch: Any, batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        loss, prediction, target, mask = self._step(batch)
        self.log("val/loss", loss, batch_size=batch.num_graphs, prog_bar=True)
        self._val_buffer.append((prediction.detach(), target.detach(), mask.detach()))
        return loss

    def test_step(self, batch: Any, batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        """Touched once, per seed, per endpoint, at the very end.

        Accumulates only. Nothing is logged from here, so there is no test value for a callback to
        monitor even if one were misconfigured to try.
        """
        loss, prediction, target, mask = self._step(batch)
        self._test_buffer.append((prediction.detach(), target.detach(), mask.detach()))
        return loss

    def _drain(
        self, buffer: list[tuple[torch.Tensor, torch.Tensor, torch.Tensor]]
    ) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
        """Concatenate a buffer into labelled (y_true, y_pred) arrays, dropping masked entries."""
        predictions = torch.cat([item[0] for item in buffer]).float()
        targets = torch.cat([item[1] for item in buffer]).float()
        masks = torch.cat([item[2] for item in buffer]).bool()
        buffer.clear()

        if self.head.is_classification:
            # Probabilities, because roc-auc and pr-auc score a ranking, not a thresholded label.
            predictions = torch.sigmoid(predictions)

        keep = masks.reshape(-1)
        # float64 because the metrics compute in double; a float32 Spearman on a large fold
        # accumulates visible error in the rank correlation.
        y_pred = predictions.reshape(-1)[keep].cpu().numpy().astype(np.float64)
        y_true = targets.reshape(-1)[keep].cpu().numpy().astype(np.float64)

        # Undo the train-fold standardisation. Without this a reported MAE is in standard
        # deviations, not the endpoint's units, and silently looks far better than it is --
        # caco2_wang's sigma is 0.771, so an MAE of 0.5 sigma would print as 0.5 against a
        # published 0.274 and appear merely mediocre rather than wrong.
        # Skipped for classification, where the scaler is the identity and y_true is 0/1.
        if not self.head.is_classification and self.target_std != 1.0:
            y_pred = y_pred * self.target_std + self.target_mean
            y_true = y_true * self.target_std + self.target_mean

        return y_true, y_pred

    def on_validation_epoch_end(self) -> None:
        if not self._val_buffer:
            return
        y_true, y_pred = self._drain(self._val_buffer)
        if len(y_true) == 0:
            return
        value = score(y_true, y_pred, metric=self.metric)
        # The name the checkpoint and early-stopping callbacks monitor.
        self.log(f"val/{self.metric}", value, prog_bar=True)

    def on_test_epoch_end(self) -> None:
        if not self._test_buffer:
            return
        y_true, y_pred = self._drain(self._test_buffer)
        if len(y_true) == 0:
            return
        self.test_metrics = {self.metric: float(score(y_true, y_pred, metric=self.metric))}
        logger.info(
            "%s test %s=%.4f on %d labelled molecules",
            self.dataset,
            self.metric,
            self.test_metrics[self.metric],
            len(y_true),
        )

    def configure_optimizers(self) -> Any:  # Lightning accepts many shapes; see its own union
        optimiser = torch.optim.AdamW(
            self.parameters(), lr=self.learning_rate, weight_decay=self.weight_decay
        )
        scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
            optimiser,
            mode="min" if direction(self.metric) == "minimise" else "max",
            patience=self.scheduler_patience,
            factor=0.5,
        )
        return {
            "optimizer": optimiser,
            "lr_scheduler": {
                "scheduler": scheduler,
                # Validation, never test. The scheduler reads the same quantity early stopping does.
                "monitor": f"val/{self.metric}",
                "interval": "epoch",
            },
        }


def build_module(
    *,
    dataset: str,
    task: str,
    metric: str,
    node_dim: int,
    edge_dim: int,
    config: dict[str, Any] | None = None,
) -> AdmetLitModule:
    """Construct from a flat config dict, so Hydra drives it without the module importing Hydra."""
    settings: dict[str, Any] = dict(config or {})
    return AdmetLitModule(
        dataset=dataset,
        task=task,
        metric=metric,
        node_dim=node_dim,
        edge_dim=edge_dim,
        **settings,
    )


__all__ = ["IMPLEMENTED_BRANCHES", "AdmetLitModule", "build_module"]
