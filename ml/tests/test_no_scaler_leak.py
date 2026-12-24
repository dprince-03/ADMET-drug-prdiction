"""The most common silent leak in this field.

StandardScaler for descriptors, and any target scaler, are fitted on the train fold ONLY, then
applied to validation and test (CLAUDE.md section 6). Fitting before splitting inflates every
downstream number in a way that no metric reveals.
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


def test_descriptor_scaler_sees_only_train_fold() -> None:
    """The fitted scaler's statistics must match the train fold's, not the whole dataset's."""
    raise NotImplementedError


def test_token_vocabulary_built_from_train_only() -> None:
    """A symbol appearing only in test must map to <unk>, not to an id of its own."""
    raise NotImplementedError
