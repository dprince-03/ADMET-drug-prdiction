"""GINE encoder over the molecular graph. Output [B, 256] (05-MODELS section 2)."""

from __future__ import annotations

import torch
from torch import nn


class GINEEncoder(nn.Module):
    """Edge-featured GIN. Reads its input dimensions from the featuriser config, not constants."""

    def __init__(self, *, layers: int, hidden: int, out_dim: int, dropout: float) -> None:
        raise NotImplementedError

    def forward(self, batch: object) -> torch.Tensor:
        raise NotImplementedError
