"""3-layer LSTM decoder with Luong attention over the encoder states."""

from __future__ import annotations

import torch
from torch import nn


class RetroDecoder(nn.Module):
    def __init__(self, *, vocab_size: int, embedding: int, hidden: int, layers: int) -> None:
        raise NotImplementedError

    def forward(
        self, ids: torch.Tensor, state: tuple[torch.Tensor, torch.Tensor], memory: torch.Tensor
    ) -> tuple[torch.Tensor, tuple[torch.Tensor, torch.Tensor]]:
        raise NotImplementedError
