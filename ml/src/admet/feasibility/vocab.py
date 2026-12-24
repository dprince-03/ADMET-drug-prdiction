"""Reaction vocabulary, built from the training reactions only. Same leak guard as elsewhere."""

from __future__ import annotations


def build_vocab(train_reactions: list[str], *, min_frequency: int = 1) -> dict[str, int]:
    raise NotImplementedError
