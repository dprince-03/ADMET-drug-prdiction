"""Masked loss zeroes. One of the three critical phase 1 tests.

Not every molecule carries every label. An absent label must contribute EXACTLY zero gradient --
not a small one, not a mean-imputed one. A nearly-zero contribution is a slow leak of the
imputation value into the model.
"""

from __future__ import annotations


def test_absent_label_contributes_zero_gradient() -> None:
    raise NotImplementedError


def test_all_absent_batch_produces_zero_loss() -> None:
    """A batch with no labels at all must not produce NaN."""
    raise NotImplementedError
