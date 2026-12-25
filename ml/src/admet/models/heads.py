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
    """One endpoint. Regression or binary, per that endpoint's config.

    Both tasks emit a single unbounded number of shape ``[B, 1]``. For a binary endpoint that is a
    **logit**, not a probability: ``masked_loss`` uses
    ``binary_cross_entropy_with_logits``, which is numerically stable in a way that a sigmoid
    followed by ``binary_cross_entropy`` is not. Anything needing a probability applies the sigmoid
    itself, at the point of use -- see :meth:`probabilities`.

    ``task`` is validated at construction through :func:`admet.tasks.is_classification`, which
    raises on an unrecognised string rather than defaulting to regression. A typo in an endpoint
    config must not quietly train a classifier with MSE.
    """

    def __init__(self, *, in_dim: int, task: str, hidden: int = 128, dropout: float = 0.1) -> None:
        super().__init__()
        # Raises on an unknown task. Called for that effect, before any layer is built.
        self.is_classification = is_classification(task)
        self.task = task
        self.in_dim = in_dim

        self.net = nn.Sequential(
            nn.Linear(in_dim, hidden),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Returns ``[B, 1]``: a logit for a binary endpoint, a value for a regression endpoint."""
        if x.shape[-1] != self.in_dim:
            raise ValueError(f"head expected {self.in_dim} input features, got {x.shape[-1]}")
        prediction: torch.Tensor = self.net(x)
        return prediction

    def probabilities(self, x: torch.Tensor) -> torch.Tensor:
        """Positive-class probabilities, for a binary endpoint only.

        Separate from ``forward`` so the training path cannot accidentally feed probabilities to a
        logit-expecting loss. Both ``roc-auc`` and ``pr-auc`` are computed on these, since a
        thresholded label throws away the ranking those metrics measure.
        """
        if not self.is_classification:
            raise ValueError(
                f"probabilities() is meaningless for a {self.task} endpoint; use forward()"
            )
        return torch.sigmoid(self.forward(x))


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
