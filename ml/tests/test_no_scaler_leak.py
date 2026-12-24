"""The most common silent leak in this field.

StandardScaler for descriptors, and any target scaler, are fitted on the train fold ONLY, then
applied to validation and test (CLAUDE.md section 6). Fitting before splitting inflates every
downstream number in a way that no metric reveals.
"""

from __future__ import annotations

import numpy as np
import pytest

from admet.featurisers.descriptors import apply_scaler, fit_scaler, select_columns
from admet.featurisers.tokens import UNK_TOKEN, encode, tokenise
from admet.featurisers.vocab import DEFAULT_SPECIALS, build_vocab


def test_descriptor_scaler_sees_only_train_fold() -> None:
    """The fitted scaler's statistics must match the train fold's, not the whole dataset's."""
    rng = np.random.default_rng(0)
    train = rng.normal(loc=0.0, scale=1.0, size=(100, 5))
    # A test fold on a deliberately different scale. If the scaler were fitted on both, its mean
    # would sit between the two and neither fold would be standardised correctly.
    test = rng.normal(loc=50.0, scale=10.0, size=(40, 5))

    scaler = fit_scaler(train)

    assert np.allclose(scaler.mean_, train.mean(axis=0))
    assert np.allclose(scaler.scale_, train.std(axis=0), atol=1e-12)

    combined = np.vstack([train, test])
    assert not np.allclose(scaler.mean_, combined.mean(axis=0)), (
        "the scaler's mean matches the combined data -- it was fitted after the split boundary"
    )

    # The train fold standardises to ~N(0,1); the test fold must NOT, because it was not seen.
    scaled_train = apply_scaler(scaler, train)
    assert np.allclose(scaled_train.mean(axis=0), 0.0, atol=1e-9)
    scaled_test = apply_scaler(scaler, test)
    assert np.abs(scaled_test.mean()) > 1.0


def test_scaler_refuses_non_finite_input() -> None:
    """An inf or NaN would poison the mean and silently destroy every scaled column."""
    poisoned = np.array([[1.0, 2.0], [np.inf, 4.0]])
    with pytest.raises(ValueError, match="non-finite"):
        fit_scaler(poisoned)


def test_column_selection_decided_on_train_fold() -> None:
    """A column constant in train but varying in test must still be dropped.

    Keeping it because it varies in test is test-set structure reaching the model's inputs -- the
    same class of leak as fitting the scaler too early.
    """
    train = np.array([[1.0, 7.0], [1.0, 8.0], [1.0, 9.0]])  # column 0 is constant in train
    keep = select_columns(train, drop_constant=True, drop_non_finite=True)
    assert keep.tolist() == [False, True]


def test_non_finite_column_is_dropped() -> None:
    train = np.array([[1.0, np.nan], [2.0, 5.0], [3.0, 6.0]])
    keep = select_columns(train, drop_constant=True, drop_non_finite=True)
    assert keep.tolist() == [True, False]


def test_token_vocabulary_built_from_train_only() -> None:
    """A symbol appearing only in test must map to <unk>, not to an id of its own."""
    train_smiles = ["CCO", "CCN"]
    test_smiles = "CCBr"  # bromine never appears in training

    vocab = build_vocab(train_smiles, specials=list(DEFAULT_SPECIALS))
    assert "Br" not in vocab, "a test-only symbol leaked into the vocabulary"

    ids, mask = encode(tokenise(test_smiles), vocab=vocab, max_len=16)
    # <bos> C C Br <eos> -> the Br position must carry the <unk> id.
    assert ids[3] == vocab[UNK_TOKEN]
    assert sum(mask) == 5


def test_vocabulary_is_order_independent() -> None:
    """The same training molecules in a different order must give the identical vocabulary."""
    forward = build_vocab(["CCO", "CCN", "c1ccccc1"], specials=list(DEFAULT_SPECIALS))
    backward = build_vocab(["c1ccccc1", "CCN", "CCO"], specials=list(DEFAULT_SPECIALS))
    assert forward == backward
