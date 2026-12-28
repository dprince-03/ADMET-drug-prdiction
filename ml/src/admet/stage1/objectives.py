"""The three stage-1 objectives (21-STRATEGY section 3, ADR-0014).

Self-supervised training of **our own** encoders on unlabelled molecules. No third-party weights
are loaded at any point; these modules produce the checkpoints that stage 2 starts from.

Each wraps the same encoder class the supervised model uses, so a stage-1 checkpoint loads
straight into stage 2 without a translation layer. The objective head is discarded afterwards --
it exists only to give the encoder something to learn from.
"""

from __future__ import annotations

import logging
from typing import Any

import lightning as L
import torch
from torch import nn

from admet.models.cnn import ImageEncoder
from admet.models.gnn import GINEEncoder

logger = logging.getLogger(__name__)


class MaskedAtomPretrainer(L.LightningModule):
    """GNN objective: predict the hidden atom features from their neighbourhood.

    Trained as regression over the masked atoms' feature vectors. The atom featuriser emits
    one-hot blocks concatenated with a few continuous values, so a single cross-entropy would need
    the block layout hard-coded here; MSE over the whole vector needs no such coupling and still
    forces the network to recover the atom's identity.
    """

    def __init__(
        self,
        *,
        node_dim: int,
        edge_dim: int,
        layers: int = 5,
        hidden: int = 300,
        out_dim: int = 256,
        dropout: float = 0.2,
        learning_rate: float = 1e-3,
        weight_decay: float = 1e-5,
    ) -> None:
        super().__init__()
        self.save_hyperparameters()
        self.encoder = GINEEncoder(
            node_dim=node_dim,
            edge_dim=edge_dim,
            layers=layers,
            hidden=hidden,
            out_dim=out_dim,
            dropout=dropout,
        )
        # Predicts from per-atom states, so the readout the encoder uses for graph-level output is
        # bypassed: pooling to one vector would discard exactly the per-atom detail being asked for.
        self.predictor = nn.Sequential(
            nn.Linear(hidden, hidden), nn.ReLU(), nn.Linear(hidden, node_dim)
        )
        self.learning_rate = learning_rate
        self.weight_decay = weight_decay

    def forward(self, batch: Any) -> torch.Tensor:
        states = self.encoder.node_states(batch)
        predicted: torch.Tensor = self.predictor(states[batch.masked_index])
        return predicted

    def training_step(self, batch: Any, batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        loss = nn.functional.mse_loss(self(batch), batch.masked_target)
        self.log("stage1/train_loss", loss, prog_bar=True, batch_size=batch.num_graphs)
        return loss

    def validation_step(self, batch: Any, batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        loss = nn.functional.mse_loss(self(batch), batch.masked_target)
        self.log("stage1/val_loss", loss, prog_bar=True, batch_size=batch.num_graphs)
        return loss

    def configure_optimizers(self) -> Any:
        return torch.optim.AdamW(
            self.parameters(), lr=self.learning_rate, weight_decay=self.weight_decay
        )


class SmilesLanguageModel(L.LightningModule):
    """LSTM objective: next-token prediction over SMILES.

    Unidirectional for this stage. A bidirectional LSTM sees the token it is asked to predict,
    which makes next-token prediction trivial and teaches the encoder nothing. Stage 2 rebuilds
    the branch bidirectional and transfers the embedding and the forward direction's weights.
    """

    def __init__(
        self,
        *,
        vocab_size: int,
        layers: int = 2,
        hidden: int = 256,
        embedding_dim: int = 128,
        dropout: float = 0.3,
        learning_rate: float = 3e-4,
        weight_decay: float = 1e-5,
    ) -> None:
        super().__init__()
        self.save_hyperparameters()
        self.embedding = nn.Embedding(vocab_size, embedding_dim, padding_idx=0)
        self.lstm = nn.LSTM(
            input_size=embedding_dim,
            hidden_size=hidden,
            num_layers=layers,
            batch_first=True,
            dropout=dropout if layers > 1 else 0.0,
        )
        self.predictor = nn.Linear(hidden, vocab_size)
        # <pad> is ignored, or the model would score well by predicting padding on short molecules.
        self.loss = nn.CrossEntropyLoss(ignore_index=0)
        self.learning_rate = learning_rate
        self.weight_decay = weight_decay

    def forward(self, ids: torch.Tensor) -> torch.Tensor:
        output, _ = self.lstm(self.embedding(ids))
        logits: torch.Tensor = self.predictor(output)
        return logits

    def _step(self, batch: dict[str, torch.Tensor]) -> torch.Tensor:
        ids = batch["ids"]
        # Predict token t+1 from everything up to t.
        logits = self(ids[:, :-1])
        targets = ids[:, 1:]
        loss: torch.Tensor = self.loss(logits.reshape(-1, logits.shape[-1]), targets.reshape(-1))
        return loss

    def training_step(self, batch: dict[str, torch.Tensor], batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        loss = self._step(batch)
        self.log("stage1/train_loss", loss, prog_bar=True)
        return loss

    def validation_step(self, batch: dict[str, torch.Tensor], batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        loss = self._step(batch)
        self.log("stage1/val_loss", loss, prog_bar=True)
        return loss

    def transfer_state(self) -> dict[str, torch.Tensor]:
        """Weights a stage-2 `SequenceEncoder` can adopt.

        Only the embedding transfers cleanly. The stage-2 branch is bidirectional, so its LSTM
        tensors are twice the width of these and cannot be copied element-wise; the forward
        direction's weights are therefore mapped onto the `_l{n}` (forward) parameters only, and
        the reverse direction starts from its own initialisation.
        """
        state: dict[str, torch.Tensor] = {"embedding.weight": self.embedding.weight.detach()}
        for name, tensor in self.lstm.state_dict().items():
            if name.endswith("_reverse"):
                continue
            state[f"lstm.{name}"] = tensor.detach()
        return state

    def configure_optimizers(self) -> Any:
        return torch.optim.AdamW(
            self.parameters(), lr=self.learning_rate, weight_decay=self.weight_decay
        )


class ContrastiveImagePretrainer(L.LightningModule):
    """CNN objective: two renderings of one molecule should embed together (NT-Xent).

    The negatives are the other molecules in the batch, so batch size is a hyperparameter of the
    task and not only of throughput: a larger batch is a harder and more informative problem.
    """

    def __init__(
        self,
        *,
        in_channels: int = 1,
        out_dim: int = 128,
        projection_dim: int = 64,
        temperature: float = 0.1,
        dropout: float = 0.2,
        learning_rate: float = 1e-3,
        weight_decay: float = 1e-5,
    ) -> None:
        super().__init__()
        self.save_hyperparameters()
        if temperature <= 0:
            raise ValueError(f"temperature must be positive, got {temperature}")
        self.encoder = ImageEncoder(in_channels=in_channels, out_dim=out_dim, dropout=dropout)
        # Contrastive loss is applied in a projected space and the projection is then thrown away:
        # the representation one layer back transfers better, which is the standard finding.
        self.projection = nn.Sequential(
            nn.Linear(out_dim, out_dim), nn.ReLU(), nn.Linear(out_dim, projection_dim)
        )
        self.temperature = temperature
        self.learning_rate = learning_rate
        self.weight_decay = weight_decay

    def _embed(self, images: torch.Tensor) -> torch.Tensor:
        projected: torch.Tensor = self.projection(self.encoder(images))
        normalised: torch.Tensor = nn.functional.normalize(projected, dim=-1)
        return normalised

    def _nt_xent(self, left: torch.Tensor, right: torch.Tensor) -> torch.Tensor:
        batch = left.shape[0]
        if batch < 2:
            # With one molecule there are no negatives and the loss is degenerate.
            return left.sum() * 0.0

        features = torch.cat([left, right], dim=0)
        similarity = features @ features.T / self.temperature

        # A sample must not be its own positive.
        eye = torch.eye(2 * batch, dtype=torch.bool, device=features.device)
        similarity = similarity.masked_fill(eye, float("-inf"))

        # Row i's positive is its partner view: i+batch for the first half, i-batch for the second.
        targets = torch.cat(
            [
                torch.arange(batch, 2 * batch, device=features.device),
                torch.arange(0, batch, device=features.device),
            ]
        )
        return nn.functional.cross_entropy(similarity, targets)

    def _step(self, batch: dict[str, torch.Tensor]) -> torch.Tensor:
        return self._nt_xent(self._embed(batch["view_a"]), self._embed(batch["view_b"]))

    def training_step(self, batch: dict[str, torch.Tensor], batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        loss = self._step(batch)
        self.log("stage1/train_loss", loss, prog_bar=True)
        return loss

    def validation_step(self, batch: dict[str, torch.Tensor], batch_idx: int) -> torch.Tensor:  # noqa: ARG002
        loss = self._step(batch)
        self.log("stage1/val_loss", loss, prog_bar=True)
        return loss

    def configure_optimizers(self) -> Any:
        return torch.optim.AdamW(
            self.parameters(), lr=self.learning_rate, weight_decay=self.weight_decay
        )


OBJECTIVES = {
    "gnn": MaskedAtomPretrainer,
    "lstm": SmilesLanguageModel,
    "cnn": ContrastiveImagePretrainer,
}

__all__ = [
    "OBJECTIVES",
    "ContrastiveImagePretrainer",
    "MaskedAtomPretrainer",
    "SmilesLanguageModel",
]
