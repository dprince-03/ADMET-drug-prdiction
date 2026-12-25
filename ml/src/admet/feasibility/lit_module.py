"""Lightning module for one-step retrosynthesis (13-FEASIBILITY section 5)."""

from __future__ import annotations

import logging
import math
from typing import Any

import lightning.pytorch as pl
import torch
from torch import Tensor, nn

from admet.feasibility.seq2seq import RetrosynthesisSeq2Seq
from admet.feasibility.vocab import ReactionVocab

logger = logging.getLogger(__name__)


class RetrosynthesisModule(pl.LightningModule):
    """Teacher-forced training with label smoothing and inverse-square-root warmup."""

    def __init__(
        self,
        vocab: ReactionVocab,
        *,
        embedding_dim: int = 256,
        hidden_size: int = 512,
        num_layers: int = 3,
        dropout: float = 0.3,
        learning_rate: float = 1e-3,
        weight_decay: float = 1e-5,
        label_smoothing: float = 0.1,
        warmup_steps: int = 4000,
    ) -> None:
        super().__init__()
        # The vocab is an object, not a hyperparameter; saving it would pickle it into every
        # checkpoint and make the file unreadable without this exact class on the path.
        self.save_hyperparameters(ignore=["vocab"])
        self.vocab = vocab

        self.model = RetrosynthesisSeq2Seq(
            vocab_size=len(vocab),
            embedding_dim=embedding_dim,
            hidden_size=hidden_size,
            num_layers=num_layers,
            dropout=dropout,
            pad_id=vocab.pad_id,
        )
        self.loss = nn.CrossEntropyLoss(
            ignore_index=vocab.pad_id, label_smoothing=label_smoothing
        )
        self.warmup_steps = warmup_steps
        self.learning_rate = learning_rate
        self.weight_decay = weight_decay

    def forward(self, source: Tensor, lengths: Tensor, target_in: Tensor) -> Tensor:
        logits: Tensor = self.model(source, lengths, target_in)
        return logits

    def _step(self, batch: dict[str, Tensor]) -> tuple[Tensor, Tensor]:
        source, lengths, target = batch["source"], batch["source_lengths"], batch["target"]

        # Teacher forcing at 1.0: the decoder is fed the true previous token and predicts the
        # next, so the input is the target without its last token and the labels are the target
        # without its first.
        logits = self.model(source, lengths, target[:, :-1])
        labels = target[:, 1:]
        loss = self.loss(logits.reshape(-1, logits.size(-1)), labels.reshape(-1))

        with torch.no_grad():
            predicted = logits.argmax(dim=-1)
            real = labels != self.vocab.pad_id
            # Per-token accuracy, logged as a cheap progress signal only. It is NOT the metric:
            # a sequence is right only if every token is, and 13-FEASIBILITY section 7's headline
            # number is top-k exact match, computed with beam search in eval.py.
            accuracy = ((predicted == labels) & real).sum() / real.sum().clamp(min=1)
        return loss, accuracy

    def training_step(self, batch: dict[str, Tensor], batch_idx: int) -> Tensor:  # noqa: ARG002
        loss, accuracy = self._step(batch)
        self.log("train/loss", loss, prog_bar=True, batch_size=batch["source"].size(0))
        self.log("train/token_acc", accuracy, batch_size=batch["source"].size(0))
        return loss

    def validation_step(self, batch: dict[str, Tensor], batch_idx: int) -> Tensor:  # noqa: ARG002
        loss, accuracy = self._step(batch)
        self.log("val/loss", loss, prog_bar=True, batch_size=batch["source"].size(0))
        self.log("val/token_acc", accuracy, prog_bar=True, batch_size=batch["source"].size(0))
        return loss

    def configure_optimizers(self) -> Any:  # Lightning accepts many shapes; see its own union
        optimiser = torch.optim.AdamW(
            self.parameters(), lr=self.learning_rate, weight_decay=self.weight_decay
        )

        def inverse_sqrt(step: int) -> float:
            """Linear warmup then 1/sqrt decay, as a multiplier on the base rate."""
            if step < self.warmup_steps:
                return (step + 1) / self.warmup_steps
            return math.sqrt(self.warmup_steps / (step + 1))

        return {
            "optimizer": optimiser,
            "lr_scheduler": {
                "scheduler": torch.optim.lr_scheduler.LambdaLR(optimiser, inverse_sqrt),
                # Stepped per BATCH, not per epoch: a warmup measured in steps that advances once
                # an epoch would still be warming up long after training ended.
                "interval": "step",
            },
        }


__all__ = ["RetrosynthesisModule"]
