"""Decoder: 3-layer LSTM with Luong general attention (13-FEASIBILITY section 5)."""

from __future__ import annotations

import torch
from torch import Tensor, nn


class LuongAttention(nn.Module):
    """General (bilinear) attention: score = decoder_state @ W @ encoder_state."""

    def __init__(self, hidden_size: int) -> None:
        super().__init__()
        self.score = nn.Linear(hidden_size, hidden_size, bias=False)

    def forward(self, query: Tensor, states: Tensor, mask: Tensor) -> tuple[Tensor, Tensor]:
        # query (batch, hidden) -> (batch, 1, hidden); states (batch, source_len, hidden)
        scores = torch.bmm(self.score(query).unsqueeze(1), states.transpose(1, 2)).squeeze(1)

        # Padding is masked BEFORE the softmax, not zeroed after. Zeroing afterwards leaves the
        # remaining weights not summing to one, so every context vector is scaled by how much
        # padding its row happened to carry -- a bug that trains through quietly.
        scores = scores.masked_fill(~mask, float("-inf"))
        weights = torch.softmax(scores, dim=-1)
        context = torch.bmm(weights.unsqueeze(1), states).squeeze(1)
        return context, weights


class ReactionDecoder(nn.Module):
    """One step or a full teacher-forced pass over the reactant SMILES."""

    def __init__(
        self,
        embedding: nn.Embedding,
        vocab_size: int,
        *,
        hidden_size: int = 512,
        num_layers: int = 3,
        dropout: float = 0.3,
    ) -> None:
        super().__init__()
        self.embedding = embedding
        self.hidden_size = hidden_size
        self.lstm = nn.LSTM(
            # Input feeding: the previous step's attentional vector is concatenated to the
            # embedding, so the decoder knows what it already attended to.
            input_size=embedding.embedding_dim + hidden_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        self.attention = LuongAttention(hidden_size)
        self.combine = nn.Linear(2 * hidden_size, hidden_size)
        self.dropout = nn.Dropout(dropout)
        self.project = nn.Linear(hidden_size, vocab_size)

    def step(
        self,
        token: Tensor,
        state: tuple[Tensor, Tensor],
        feed: Tensor,
        encoder_states: Tensor,
        mask: Tensor,
    ) -> tuple[Tensor, tuple[Tensor, Tensor], Tensor]:
        """One token. Returns (logits, new state, new attentional vector)."""
        embedded = self.dropout(self.embedding(token))
        output, new_state = self.lstm(torch.cat([embedded, feed], dim=-1).unsqueeze(1), state)
        query = output.squeeze(1)

        context, _ = self.attention(query, encoder_states, mask)
        attentional = torch.tanh(self.combine(torch.cat([context, query], dim=-1)))
        return self.project(self.dropout(attentional)), new_state, attentional

    def forward(
        self,
        targets: Tensor,
        state: tuple[Tensor, Tensor],
        encoder_states: Tensor,
        mask: Tensor,
    ) -> Tensor:
        """Teacher-forced pass. `targets` excludes the final token; returns logits per position."""
        batch = targets.size(0)
        feed = targets.new_zeros((batch, self.hidden_size), dtype=encoder_states.dtype)
        logits: list[Tensor] = []

        for position in range(targets.size(1)):
            step_logits, state, feed = self.step(
                targets[:, position], state, feed, encoder_states, mask
            )
            logits.append(step_logits)
        return torch.stack(logits, dim=1)


__all__ = ["LuongAttention", "ReactionDecoder"]
