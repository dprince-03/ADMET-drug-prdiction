"""Masked loss zeroes. One of the three critical phase 1 tests.

Not every molecule carries every label. An absent label must contribute EXACTLY zero gradient --
not a small one, not a mean-imputed one. A nearly-zero contribution is a slow leak of the
imputation value into the model.
"""

from __future__ import annotations

import pytest
import torch

from admet.models.heads import masked_loss


def test_absent_label_contributes_zero_gradient() -> None:
    """The gradient at a masked position must be exactly 0.0, not merely small."""
    pred = torch.tensor([[0.5, 2.0, -1.0]], requires_grad=True)
    target = torch.tensor([[1.0, 0.0, 3.0]])
    mask = torch.tensor([[1.0, 0.0, 1.0]])

    loss = masked_loss(pred, target, mask, task="regression")
    loss.backward()

    assert pred.grad is not None
    assert pred.grad[0, 1].item() == 0.0, "a masked position received gradient"
    assert pred.grad[0, 0].item() != 0.0
    assert pred.grad[0, 2].item() != 0.0


def test_masked_position_value_cannot_change_the_loss() -> None:
    """Whatever sits at a masked position must not move the loss at all.

    This is the strongest form of the guarantee: not "contributes little" but "contributes
    nothing", checked by changing the masked target to an extreme value.
    """
    pred = torch.tensor([[0.5, 2.0]])
    mask = torch.tensor([[1.0, 0.0]])

    first = masked_loss(pred, torch.tensor([[1.0, 0.0]]), mask, task="regression")
    second = masked_loss(pred, torch.tensor([[1.0, 1e9]]), mask, task="regression")
    assert first.item() == second.item()


def test_nan_target_at_masked_position_does_not_propagate() -> None:
    """NaN is the usual encoding for 'no label'. 0 * NaN is NaN, so masking must precede the loss."""
    pred = torch.tensor([[0.5, 2.0]], requires_grad=True)
    target = torch.tensor([[1.0, float("nan")]])
    mask = torch.tensor([[1.0, 0.0]])

    loss = masked_loss(pred, target, mask, task="regression")
    assert torch.isfinite(loss), "NaN from a masked position leaked into the loss"

    loss.backward()
    assert pred.grad is not None
    assert torch.isfinite(pred.grad).all(), "NaN reached the gradient"


def test_all_absent_batch_produces_zero_loss() -> None:
    """A batch with no labels at all must not produce NaN."""
    pred = torch.tensor([[0.5, 2.0]], requires_grad=True)
    target = torch.tensor([[float("nan"), float("nan")]])
    mask = torch.tensor([[0.0, 0.0]])

    loss = masked_loss(pred, target, mask, task="regression")
    assert torch.isfinite(loss)
    assert loss.item() == 0.0

    loss.backward()
    assert pred.grad is not None
    assert torch.equal(pred.grad, torch.zeros_like(pred))


def test_masked_mean_is_over_labelled_entries_only() -> None:
    """The divisor is the number of real labels, so batches stay comparable."""
    pred = torch.tensor([[1.0, 1.0, 1.0, 1.0]])
    target = torch.tensor([[0.0, 0.0, 0.0, 0.0]])

    two_labels = masked_loss(pred, target, torch.tensor([[1.0, 1.0, 0.0, 0.0]]), task="regression")
    four_labels = masked_loss(pred, target, torch.tensor([[1.0, 1.0, 1.0, 1.0]]), task="regression")
    # Every residual is 1.0, so the mean over labelled entries is 1.0 either way. Dividing by the
    # full width instead would make the two-label batch report 0.5.
    assert two_labels.item() == pytest.approx(1.0)
    assert four_labels.item() == pytest.approx(1.0)


def test_classification_masks_the_same_way() -> None:
    pred = torch.tensor([[0.0, 5.0]], requires_grad=True)
    target = torch.tensor([[1.0, 0.0]])
    mask = torch.tensor([[1.0, 0.0]])

    loss = masked_loss(pred, target, mask, task="classification")
    loss.backward()
    assert pred.grad is not None
    assert pred.grad[0, 1].item() == 0.0


def test_shape_mismatch_is_refused() -> None:
    with pytest.raises(ValueError, match="matching shapes"):
        masked_loss(torch.zeros(1, 3), torch.zeros(1, 2), torch.ones(1, 3), task="regression")


def test_unknown_task_is_refused() -> None:
    with pytest.raises(ValueError, match="unknown task"):
        masked_loss(torch.zeros(1, 2), torch.zeros(1, 2), torch.ones(1, 2), task="ranking")
