"""Masked loss zeroes. One of the three critical phase 1 tests.

Not every molecule carries every label. An absent label must contribute EXACTLY zero gradient --
not a small one, not a mean-imputed one. A nearly-zero contribution is a slow leak of the
imputation value into the model.
"""

from __future__ import annotations

import pytest

# Declared-pending, not suppressed. These tests describe guarantees phase 1 must deliver; until
# the implementation lands they raise NotImplementedError, and pytest reports them as XFAIL with
# a visible count rather than as failures. strict=False so that the moment one genuinely passes
# it is reported as XPASS instead of silently going green.
#
# Remove this marker as each guarantee is implemented. A green suite that asserts nothing would
# be worse than a red one; an explicitly pending suite is neither.
pytestmark = pytest.mark.xfail(
    reason="phase 1 not yet implemented", strict=False, raises=NotImplementedError
)


def test_absent_label_contributes_zero_gradient() -> None:
    raise NotImplementedError


def test_all_absent_batch_produces_zero_loss() -> None:
    """A batch with no labels at all must not produce NaN."""
    raise NotImplementedError
