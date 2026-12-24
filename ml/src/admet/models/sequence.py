"""BiLSTM over SMILES tokens. Output [B, 256] (05-MODELS section 3)."""

from __future__ import annotations

import torch
from torch import nn


class SequenceEncoder(nn.Module):
    """Embedding -> BiLSTM -> masked pooling. The mask matters: padding must not be pooled."""

    def __init__(
        self, *, vocab_size: int, layers: int, hidden: int, out_dim: int, dropout: float
    ) -> None:
        raise NotImplementedError

    def forward(self, ids: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        raise NotImplementedError
