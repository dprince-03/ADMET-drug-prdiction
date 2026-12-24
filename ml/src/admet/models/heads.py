"""Per-endpoint prediction heads, and the masked loss.

Masked because not every molecule carries every label. ``test_masked_loss_zeroes`` -- one of the
three critical phase 1 tests -- asserts an absent label contributes exactly zero gradient, not a
small one.
"""

from __future__ import annotations

import torch
from torch import nn

from admet.tasks import is_classification


class EndpointHead(nn.Module):
    """One endpoint. Regression or binary, per that endpoint's config."""

    def __init__(self, *, in_dim: int, task: str) -> None:
        raise NotImplementedError

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        raise NotImplementedError


def masked_loss(
    pred: torch.Tensor, target: torch.Tensor, mask: torch.Tensor, *, task: str
) -> torch.Tensor:
    """Loss over labelled entries only. An absent label must contribute exactly zero.

    The mask is applied to the per-element loss and the sum is divided by the number of labelled
    entries, so the result is the mean over real labels and is comparable between batches with
    different numbers of them.

    Two details carry the guarantee:

    * The target is sanitised with ``torch.where`` before the loss is computed. An absent label is
      often NaN, and ``0 * NaN`` is NaN, so masking *after* the loss would propagate NaN through
      the whole batch -- multiplying by zero is not enough to remove it.
    * An entirely unlabelled batch returns a hard zero rather than ``0/0``. Returning NaN there
      would poison the optimiser on the first such batch; returning zero simply contributes no
      gradient, which is the honest outcome.
    """
    if pred.shape != target.shape or pred.shape != mask.shape:
        raise ValueError(
            f"masked_loss needs matching shapes, got pred={tuple(pred.shape)}, "
            f"target={tuple(target.shape)}, mask={tuple(mask.shape)}"
        )

    valid = mask.to(pred.dtype)
    # Replace absent targets with a finite placeholder BEFORE the loss, so no NaN is ever created.
    # The placeholder's value is irrelevant: those entries are multiplied by a zero mask.
    safe_target = torch.where(mask.bool(), target, torch.zeros_like(target))

    if is_classification(task):
        per_element = nn.functional.binary_cross_entropy_with_logits(
            pred, safe_target, reduction="none"
        )
    else:
        per_element = nn.functional.mse_loss(pred, safe_target, reduction="none")

    labelled = valid.sum()
    if labelled == 0:
        # Keep it attached to the graph so the caller still gets a tensor that backprops to a
        # zero gradient, rather than a constant that breaks `.backward()`.
        return (per_element * valid).sum()
    return (per_element * valid).sum() / labelled
