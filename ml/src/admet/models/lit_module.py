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
from admet.models.cnn import DescriptorEncoder, FingerprintMLP, ImageEncoder
from admet.models.fusion import PATHS, FusionOutput, GatedFusion, summarise_gates
from admet.models.gnn import GINEEncoder
from admet.models.heads import EndpointHead, masked_loss
from admet.models.minimol_branch import MiniMolHead
from admet.models.sequence import SequenceEncoder

logger = logging.getLogger(__name__)

#: Branches this module knows how to build. A config naming anything else is rejected at
#: construction rather than silently ignored, so asking for a branch that does not exist fails
#: loudly instead of quietly training a smaller model than the experiment record claims.
IMPLEMENTED_BRANCHES = ("gnn", "lstm", "cnn", "dnn", "minimol")

#: How a branch name expands into fusion paths. `cnn` contributes two, because 06-EVALUATION
#: section 4a defines the `gnn+cnn` configuration as "what the image **and descriptor** views add"
#: -- the descriptor MLP travels with that branch but is gated separately (05-MODELS section 5).
BRANCH_PATHS: dict[str, tuple[str, ...]] = {
    "gnn": ("gnn",),
    # MiniMol replaces the graph view rather than joining it: two GINE encoders reading the same
    # molecule would be largely redundant, and ADR-0014 adopts it AS the GNN branch.
    "minimol": ("minimol",),
    "lstm": ("lstm",),
    "cnn": ("cnn", "descriptors"),
}

#: The `dnn` ablation stands alone: an MLP on the same fingerprint and descriptors XGBoost sees.
#: It is not a view to fuse, it is the control that isolates whether graph structure earns its
#: place, so combining it with the fusion branches would answer no question.
STANDALONE_BRANCHES = ("dnn",)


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
        vocab_size: int = 0,
        descriptor_dim: int = 0,
        fingerprint_dim: int = 0,
        lstm_layers: int = 2,
        lstm_hidden: int = 256,
        lstm_out: int = 256,
        lstm_dropout: float = 0.3,
        lstm_embedding: int = 128,
        image_channels: int = 1,
        image_out: int = 128,
        descriptor_hidden: int = 128,
        descriptor_out: int = 64,
        dnn_out: int = 256,
        trunk_hidden: int = 512,
        trunk_out: int = 256,
        trunk_dropout: float = 0.2,
        gate_enabled: bool = True,
        branch_dropout: float = 0.1,
        gate_entropy_weight: float = 0.01,
        gate_logit_penalty: float = 0.001,
        global_gate: bool = True,
        gate_lr_scale: float = 10.0,
        gate_warmup_epochs: int = 0,
        gnn_layers: int = 5,
        gnn_hidden: int = 300,
        gnn_out: int = 256,
        gnn_dropout: float = 0.2,
        minimol_hidden: int = 256,
        minimol_out: int = 256,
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
                f"branch(es) {unknown} are not implemented; available: {list(IMPLEMENTED_BRANCHES)}"
            )
        if not branches:
            raise ValueError("at least one branch is required")

        standalone = [branch for branch in branches if branch in STANDALONE_BRANCHES]
        if standalone and len(branches) > 1:
            raise ValueError(
                f"branch(es) {standalone} cannot be combined with others: it is a standalone "
                f"control, not a view to fuse. Got {list(branches)}."
            )

        # Recorded in the checkpoint and in MLflow, so a run can be rebuilt from its own record.
        self.save_hyperparameters()

        self.dataset = dataset
        self.task = task
        self.metric = metric
        self.branches = tuple(branches)

        # Paths, in canonical order, that the requested branches expand to.
        requested: list[str] = []
        for branch in self.branches:
            for path in BRANCH_PATHS.get(branch, ()):
                if path not in requested:
                    requested.append(path)
        self.paths: tuple[str, ...] = tuple(path for path in PATHS if path in requested)

        # Only the encoders the configuration asks for are built. An unused branch would otherwise
        # contribute parameters to the optimiser and to the reported parameter count, which would
        # make the ablation's "what does this branch cost" column wrong.
        self.gnn: GINEEncoder | None = None
        self.sequence: SequenceEncoder | None = None
        self.image: ImageEncoder | None = None
        self.descriptor: DescriptorEncoder | None = None
        self.dnn: FingerprintMLP | None = None
        self.minimol: MiniMolHead | None = None
        self.fusion: GatedFusion | None = None

        if "dnn" in self.branches:
            if fingerprint_dim < 1 or descriptor_dim < 1:
                raise ValueError(
                    "the dnn branch needs fingerprint_dim and descriptor_dim; the data module "
                    "supplies both from the featurised layer"
                )
            self.dnn = FingerprintMLP(
                in_dim=fingerprint_dim + descriptor_dim, out_dim=dnn_out, dropout=trunk_dropout
            )
            embedding_dim = dnn_out
        else:
            dims: dict[str, int] = {}
            if "gnn" in self.paths:
                self.gnn = GINEEncoder(
                    node_dim=node_dim,
                    edge_dim=edge_dim,
                    layers=gnn_layers,
                    hidden=gnn_hidden,
                    out_dim=gnn_out,
                    dropout=gnn_dropout,
                )
                dims["gnn"] = gnn_out
            if "minimol" in self.paths:
                self.minimol = MiniMolHead(
                    hidden=minimol_hidden, out_dim=minimol_out, dropout=trunk_dropout
                )
                dims["minimol"] = minimol_out
            if "lstm" in self.paths:
                if vocab_size < 1:
                    raise ValueError(
                        "the lstm branch needs vocab_size; it comes from the fold's vocabulary, "
                        "which is fitted on the train split only"
                    )
                self.sequence = SequenceEncoder(
                    vocab_size=vocab_size,
                    layers=lstm_layers,
                    hidden=lstm_hidden,
                    out_dim=lstm_out,
                    dropout=lstm_dropout,
                    embedding_dim=lstm_embedding,
                )
                dims["lstm"] = lstm_out
            if "cnn" in self.paths:
                self.image = ImageEncoder(
                    in_channels=image_channels, out_dim=image_out, dropout=trunk_dropout
                )
                dims["cnn"] = image_out
            if "descriptors" in self.paths:
                if descriptor_dim < 1:
                    raise ValueError("the descriptor path needs descriptor_dim")
                self.descriptor = DescriptorEncoder(
                    in_dim=descriptor_dim,
                    hidden=descriptor_hidden,
                    out_dim=descriptor_out,
                    dropout=trunk_dropout,
                )
                dims["descriptors"] = descriptor_out

            if len(dims) > 1:
                self.fusion = GatedFusion(
                    dims=dims,
                    trunk_hidden=trunk_hidden,
                    out_dim=trunk_out,
                    dropout=trunk_dropout,
                    gate_enabled=gate_enabled,
                    branch_dropout=branch_dropout,
                    global_gate=global_gate,
                    gate_warmup_epochs=gate_warmup_epochs,
                )
                embedding_dim = trunk_out
            else:
                # A single path goes straight to the head. There is nothing for a gate to weigh
                # between, and adding the trunk would change what "the gnn configuration" means
                # relative to the phase-3 results already recorded under that name.
                embedding_dim = next(iter(dims.values()))

        self.head = EndpointHead(
            in_dim=embedding_dim, task=task, hidden=head_hidden, dropout=head_dropout
        )

        #: Averaged per endpoint into `results/gates.parquet` (06-EVALUATION section 5).
        self._gate_buffer: list[torch.Tensor] = []
        self.test_gates: dict[str, float] = {}

        #: Weight on `log 2 - H(gate)`, which shapes the gate distribution towards 0.5, and on
        #: `mean(z^2)` over the gate logits, which is the only one of the two whose gradient
        #: survives full saturation. Both oppose the winner-take-all collapse measured on
        #: 2026-12-26; see models/fusion.py. Both at 0 reproduce the pre-fix parameterisation.
        self.gate_entropy_weight = gate_entropy_weight
        self.gate_logit_penalty = gate_logit_penalty
        self.gate_lr_scale = gate_lr_scale
        self.gate_warmup_epochs = gate_warmup_epochs
        self.learning_rate = learning_rate
        self.weight_decay = weight_decay
        self.scheduler_patience = scheduler_patience
        # The train-fold target standardisation, so reported metrics come back in the endpoint's
        # own units. A val/MAE computed on standardised targets is not comparable with anything.
        self.target_mean = target_mean
        self.target_std = target_std

        # Buffers for epoch-level metrics. Lightning's `log` cannot compute AUROC, which needs the
        # whole epoch's predictions ranked together rather than a mean of per-batch values.
        self._train_buffer: list[tuple[torch.Tensor, torch.Tensor, torch.Tensor]] = []
        self._train_gate_buffer: list[torch.Tensor] = []
        self._val_buffer: list[tuple[torch.Tensor, torch.Tensor, torch.Tensor]] = []
        self._test_buffer: list[tuple[torch.Tensor, torch.Tensor, torch.Tensor]] = []
        self.test_metrics: dict[str, float] = {}

    def encode(self, batch: Any) -> tuple[torch.Tensor, FusionOutput | None]:
        """Run the configured branches.

        Returns the trunk embedding and, when more than one branch is configured, the whole
        `FusionOutput` -- the per-sample gates, the per-endpoint gates and the saturation
        penalty. A single-branch configuration has nothing to gate and returns `None`.
        """
        if self.dnn is not None:
            fingerprint = batch.fingerprint.reshape(batch.num_graphs, -1)
            features = torch.cat([fingerprint, batch.descriptors], dim=-1)
            return self.dnn(features), None

        encoded: dict[str, torch.Tensor] = {}
        if self.gnn is not None:
            encoded["gnn"] = self.gnn(batch)
        if self.minimol is not None:
            if not hasattr(batch, "minimol"):
                raise ValueError(
                    "the minimol branch needs cached MiniMol embeddings, and this dataset was "
                    "prepared without them. Run `python -I scripts/extract_minimol.py` in the MiniMol "
                    "environment; the training environment does not carry graphium."
                )
            encoded["minimol"] = self.minimol(batch.minimol)
        if self.sequence is not None:
            encoded["lstm"] = self.sequence(batch.token_ids, batch.token_mask)
        if self.image is not None:
            if not hasattr(batch, "image"):
                raise ValueError(
                    "the cnn branch needs rendered depictions, and this dataset was prepared "
                    "without them. Run `admet data prepare` with featuriser.image.enabled=true."
                )
            encoded["cnn"] = self.image(batch.image)
        if self.descriptor is not None:
            encoded["descriptors"] = self.descriptor(batch.descriptors)

        if self.fusion is not None:
            fused = self.fusion(encoded)
            return fused.embedding, fused
        return next(iter(encoded.values())), None

    def forward(self, batch: Any) -> torch.Tensor:
        embedding, _ = self.encode(batch)
        output: torch.Tensor = self.head(embedding)
        return output

    def _step(
        self, batch: Any
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor | None]:
        embedding, fused = self.encode(batch)
        prediction = self.head(embedding)
        target = batch.y.to(prediction.dtype)
        mask = batch.label_mask
        loss = masked_loss(prediction, target, mask, task=self.task)
        if fused is not None:
            # Added to the loss, not logged and forgotten: the collapse these prevent is a
            # training dynamic, so the only place they can act is the objective.
            if self.gate_entropy_weight > 0.0:
                loss = loss + self.gate_entropy_weight * fused.entropy_penalty
            if self.gate_logit_penalty > 0.0:
                loss = loss + self.gate_logit_penalty * fused.logit_penalty
        gates = None if fused is None else fused.gates
        return loss, prediction, target, mask, gates

    def training_step(self, batch: Any, batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        loss, prediction, target, mask, gates = self._step(batch)
        self.log("train/loss", loss, batch_size=batch.num_graphs, prog_bar=True)
        # Buffered so `on_train_epoch_end` can report the TRAINING metric, not just the loss.
        # Without this, telling overfitting from underfitting needs a separate diagnostic run --
        # which is exactly what it cost us once already. A train score near the ceiling beside a
        # near-chance validation score is overfitting; both low is a model that never fit at all.
        #
        # Measured in train mode, so dropout is active and the weights move within the epoch:
        # this is a LOWER bound on how well the model fits its training data, not a clean
        # evaluation of it. That is the right trade here -- a clean pass would cost a second
        # forward pass over the training fold on every epoch of all 1,320 grid runs, and a lower
        # bound already separates the two cases the diagnostic exists to tell apart.
        self._train_buffer.append((prediction.detach(), target.detach(), mask.detach()))
        if gates is not None:
            self._train_gate_buffer.append(gates.detach())
        return loss

    def on_train_epoch_start(self) -> None:
        """Hand the gate the current epoch, so the warmup hold can release itself.

        Lightning calls this before the epoch's first batch and before that epoch's validation, so
        validation sees the same held-or-released gate the training steps did. Nothing calls it
        during `trainer.test`, which is why `GatedFusion._epoch` defaults to released rather than
        to zero (`test_a_module_that_never_trained_is_not_held_at_half`).
        """
        if self.fusion is not None:
            self.fusion.set_epoch(self.current_epoch)
            if self.fusion.gate_is_held:
                logger.info(
                    "epoch %d: gate held at 0.5 (warmup %d epochs)",
                    self.current_epoch,
                    self.fusion.gate_warmup_epochs,
                )
            elif self.current_epoch == self.fusion.gate_warmup_epochs > 0:
                logger.info("epoch %d: gate released", self.current_epoch)

    def on_train_epoch_end(self) -> None:
        if not self._train_buffer:
            return
        y_true, y_pred = self._drain(self._train_buffer)
        if len(y_true) == 0:
            return
        self.log(f"train/{self.metric}", score(y_true, y_pred, metric=self.metric))
        if self._train_gate_buffer:
            averaged = torch.cat(self._train_gate_buffer).float().mean(dim=0)
            for name, value in zip(self.paths, averaged.tolist(), strict=False):
                # Per epoch, not just at test: watching a gate close on a branch during training
                # says more than its final value does.
                self.log(f"gate/{name}", value)
            self._train_gate_buffer.clear()

    def validation_step(self, batch: Any, batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        loss, prediction, target, mask, _ = self._step(batch)
        self.log("val/loss", loss, batch_size=batch.num_graphs, prog_bar=True)
        self._val_buffer.append((prediction.detach(), target.detach(), mask.detach()))
        return loss

    def test_step(self, batch: Any, batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        """Touched once, per seed, per endpoint, at the very end.

        Accumulates only. Nothing is logged from here, so there is no test value for a callback to
        monitor even if one were misconfigured to try.
        """
        loss, prediction, target, mask, gates = self._step(batch)
        self._test_buffer.append((prediction.detach(), target.detach(), mask.detach()))
        if gates is not None:
            self._gate_buffer.append(gates.detach())
        return loss

    def predict_step(self, batch: Any, batch_idx: int) -> dict[str, Any]:  # noqa: ARG002
        """Per-molecule outputs for the predictions record.

        Returns the logit as well as the prediction: for a classifier they differ by a sigmoid,
        and a calibration curve wants the logit. Targets are returned in the endpoint's own
        units, the scaler already undone, so the file needs no knowledge of how it was trained.
        """
        _, prediction, target, mask, _ = self._step(batch)
        logits = prediction.detach()
        predicted = torch.sigmoid(logits) if self.head.is_classification else logits
        truth = target.detach()
        if not self.head.is_classification and self.target_std != 1.0:
            predicted = predicted * self.target_std + self.target_mean
            truth = truth * self.target_std + self.target_mean
        return {
            "logits": logits.reshape(-1),
            "y_pred": predicted.reshape(-1),
            "y_true": torch.where(mask.reshape(-1), truth.reshape(-1), torch.nan),
            "smiles": list(batch.smiles),
        }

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

        if self._gate_buffer and self.fusion is not None:
            # The distribution, not the mean: these gates were measured bimodal on 2026-12-26 and
            # a mean over a bimodal variable describes no molecule in the set. `summarise_gates`
            # keeps the mean under the bare path name so older records stay comparable, and adds
            # the quantiles, the saturated fractions and the per-endpoint global gates beside it.
            self.test_gates = summarise_gates(
                torch.cat(self._gate_buffer),
                self.fusion.gate_names(),
                global_gates=torch.sigmoid(self.fusion.global_gate_logits),
                global_names=self.fusion.global_gate_names(),
            )
            self._gate_buffer.clear()
        logger.info(
            "%s test %s=%.4f on %d labelled molecules",
            self.dataset,
            self.metric,
            self.test_metrics[self.metric],
            len(y_true),
        )

    def _parameter_groups(self) -> list[dict[str, Any]]:
        """Two groups: the gate, and everything else.

        **Learning rate.** The gate is a handful of scalars reached only through a sigmoid, and
        the per-endpoint gate is `len(paths)` numbers for the whole dataset -- one gradient per
        batch, not one per weight per batch. At the trunk's learning rate it barely moves: on
        `dili` (475 rows, 15 epochs) both global gates were still at ~0.50, indistinguishable
        from their initialisation. A heatmap built from that would read "every branch matters
        equally on every endpoint", which is a conclusion, and a false one -- the truth is that
        nothing trained. `gate_lr_scale` (default 10) is what makes the figure mean anything.

        **Weight decay, which matters more than the learning rate here.** The gate parameters get
        `weight_decay=0.0`. AdamW's decay pulls a parameter toward zero, and these parameters are
        *logits*: zero is `sigmoid(0) = 0.5`. So decay on a gate logit is not mild regularisation,
        it is a standing prior that every branch is weighted exactly half -- pulling against the
        signal the gate exists to measure, and toward the same flat reading a learning rate that
        is too low produces. Decaying the trunk and not the gate is the same convention PyTorch
        users apply to biases and norm parameters, for the same reason.

        Returns a single group when the configuration has no gate, so an ungated run is
        bit-identical to one from before this change.
        """
        gate_names = {
            f"fusion.{name}" for name in (self.fusion.gate_parameter_names() if self.fusion else ())
        }
        gate_params = [p for n, p in self.named_parameters() if n in gate_names]
        other_params = [p for n, p in self.named_parameters() if n not in gate_names]

        # Every parameter lands in exactly one group. A name typo here would silently drop
        # tensors from the optimiser, and they would simply never train.
        assert len(gate_params) + len(other_params) == len(list(self.parameters()))

        groups: list[dict[str, Any]] = [
            {
                "params": other_params,
                "lr": self.learning_rate,
                "weight_decay": self.weight_decay,
            }
        ]
        if gate_params:
            groups.append(
                {
                    "params": gate_params,
                    "lr": self.learning_rate * self.gate_lr_scale,
                    "weight_decay": 0.0,
                }
            )
        return groups

    def configure_optimizers(self) -> Any:  # Lightning accepts many shapes; see its own union
        optimiser = torch.optim.AdamW(
            self._parameter_groups(), lr=self.learning_rate, weight_decay=self.weight_decay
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
