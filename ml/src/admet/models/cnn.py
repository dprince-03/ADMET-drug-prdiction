"""CNN over the fingerprint grid, plus the descriptor MLP. Output [B, 128] (05-MODELS section 4).

The fingerprint is treated as a 32x64 single-channel image. This is a deliberate conceit -- bit
adjacency in an ECFP carries no spatial meaning -- and the ablation is expected to say whether it
earns its place. Reporting that it does not is a result, not a failure (CLAUDE.md section 4).
"""

from __future__ import annotations

import torch
from torch import nn


class FingerprintCNN(nn.Module):
    """3-block CNN over the reshaped fingerprint, concatenated with a descriptor MLP."""

    def __init__(
        self, *, channels: list[int], fp_shape: list[int], n_descriptors: int, out_dim: int
    ) -> None:
        raise NotImplementedError

    def forward(self, fingerprint: torch.Tensor, descriptors: torch.Tensor) -> torch.Tensor:
        raise NotImplementedError
