"""Encoder: 3-layer bidirectional LSTM over the product SMILES (13-FEASIBILITY section 5)."""

from __future__ import annotations

import torch
from torch import Tensor, nn
from torch.nn.utils.rnn import pack_padded_sequence, pad_packed_sequence


class ReactionEncoder(nn.Module):
    """Product SMILES -> per-token states and a bridged initial decoder state.

    The embedding is passed in rather than created here: 13-FEASIBILITY section 5 shares one
    embedding between encoder and decoder, and two modules each owning their own would silently
    double the parameter count and stop the sharing the spec asks for.
    """

    def __init__(
        self,
        embedding: nn.Embedding,
        *,
        hidden_size: int = 512,
        num_layers: int = 3,
        dropout: float = 0.3,
        decoder_hidden: int | None = None,
    ) -> None:
        super().__init__()
        self.embedding = embedding
        self.hidden_size = hidden_size
        self.num_layers = num_layers
        decoder_hidden = decoder_hidden or hidden_size

        self.lstm = nn.LSTM(
            input_size=embedding.embedding_dim,
            hidden_size=hidden_size,
            num_layers=num_layers,
            batch_first=True,
            bidirectional=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )
        # The bridge: concatenated final forward/backward states -> the decoder's initial state.
        self.bridge_hidden = nn.Linear(2 * hidden_size, decoder_hidden)
        self.bridge_cell = nn.Linear(2 * hidden_size, decoder_hidden)
        # Encoder states are 2*hidden wide; attention scores them against decoder_hidden.
        self.project_states = nn.Linear(2 * hidden_size, decoder_hidden)
        self.dropout = nn.Dropout(dropout)

    def forward(self, tokens: Tensor, lengths: Tensor) -> tuple[Tensor, tuple[Tensor, Tensor]]:
        embedded = self.dropout(self.embedding(tokens))

        # Packed so that padding contributes nothing to the recurrence. Without this the final
        # state of a short sequence is the state after a run of <pad>, which is not the molecule.
        packed = pack_padded_sequence(
            embedded, lengths.clamp(min=1).cpu(), batch_first=True, enforce_sorted=False
        )
        output, (hidden, cell) = self.lstm(packed)
        states, _ = pad_packed_sequence(
            output, batch_first=True, total_length=int(tokens.size(1))
        )

        # (layers*2, batch, hidden) -> per-layer concatenation of the two directions.
        def _bridge(state: Tensor, projection: nn.Linear) -> Tensor:
            reshaped = state.view(self.num_layers, 2, state.size(1), self.hidden_size)
            joined = torch.cat([reshaped[:, 0], reshaped[:, 1]], dim=-1)
            return torch.tanh(projection(joined))

        initial = (_bridge(hidden, self.bridge_hidden), _bridge(cell, self.bridge_cell))
        return self.project_states(states), initial


__all__ = ["ReactionEncoder"]
