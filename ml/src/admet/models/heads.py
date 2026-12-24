"""Per-endpoint prediction heads, and the masked loss.

Masked because not every molecule carries every label. ``test_masked_loss_zeroes`` -- one of the
three critical phase 1 tests -- asserts an absent label contributes exactly zero gradient, not a
small one.
"""

from __future__ import annotations

import torch
from torch import nn


class EndpointHead(nn.Module):
    """One endpoint. Regression or binary, per that endpoint's config."""

    def __init__(self, *, in_dim: int, task: str) -> None:
        raise NotImplementedError

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        raise NotImplementedError


def masked_loss(
    pred: torch.Tensor, target: torch.Tensor, mask: torch.Tensor, *, task: str
) -> torch.Tensor:
    """Loss over labelled entries only. An absent label must contribute exactly zero."""
    raise NotImplementedError
