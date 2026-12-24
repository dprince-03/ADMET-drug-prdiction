"""The most common silent leak in this field.

StandardScaler for descriptors, and any target scaler, are fitted on the train fold ONLY, then
applied to validation and test (CLAUDE.md section 6). Fitting before splitting inflates every
downstream number in a way that no metric reveals.
"""

from __future__ import annotations


def test_descriptor_scaler_sees_only_train_fold() -> None:
    """The fitted scaler's statistics must match the train fold's, not the whole dataset's."""
    raise NotImplementedError


def test_token_vocabulary_built_from_train_only() -> None:
    """A symbol appearing only in test must map to <unk>, not to an id of its own."""
    raise NotImplementedError
