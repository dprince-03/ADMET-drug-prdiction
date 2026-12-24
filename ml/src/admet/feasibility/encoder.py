"""3-layer BiLSTM encoder over the product SMILES."""

from __future__ import annotations

import torch
from torch import nn


class RetroEncoder(nn.Module):
    def __init__(self, *, vocab_size: int, embedding: int, hidden: int, layers: int) -> None:
        raise NotImplementedError

    def forward(
        self, ids: torch.Tensor, lengths: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor]:
        raise NotImplementedError
