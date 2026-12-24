"""The learned gate. Three branch embeddings in, one weighted representation out.

The gate is a sigmoid over three scalars, logged per run (09-EXPERIMENT-PROTOCOL section 4), so
the ablation can say which branch the model actually leaned on rather than guessing from scores.
A branch whose gate value collapses to zero is reported as contributing nothing.
"""

from __future__ import annotations

import torch
from torch import nn


class GatedFusion(nn.Module):
    """Concatenate [256, 256, 128] -> 640, gate in R^3, then the shared trunk 640 -> 512 -> 256."""

    def __init__(self, *, dims: list[int], dropout: float, gate: bool = True) -> None:
        raise NotImplementedError

    def forward(self, branches: dict[str, torch.Tensor]) -> tuple[torch.Tensor, torch.Tensor]:
        """Returns (fused representation, gate values). The gate values are logged, not discarded."""
        raise NotImplementedError
