"""Token vocabulary, built from the training split only.

This is a leak guard, not a convenience. A vocabulary built over the full dataset encodes which
symbols appear in test, which is test-set structure leaking into the model's input space -- the
same class of silent error as fitting a scaler before splitting (CLAUDE.md section 6). An unseen
symbol at test time maps to <unk>, which is the honest outcome.
"""

from __future__ import annotations

from pathlib import Path


def build_vocab(
    train_smiles: list[str], *, specials: list[str], min_frequency: int = 1
) -> dict[str, int]:
    """Build a vocabulary from training SMILES alone."""
    raise NotImplementedError


def save_vocab(vocab: dict[str, int], path: Path) -> None:
    """Persist alongside the features, so serving reuses the exact training vocabulary."""
    raise NotImplementedError
