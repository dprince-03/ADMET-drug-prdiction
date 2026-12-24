"""Chemistry-aware SMILES tokenisation.

A character-level split would turn ``Cl`` into a chlorine-free carbon followed by an L, so the
regex treats ``Cl``, ``Br``, bracketed atoms and ring digits as single tokens.
"""

from __future__ import annotations


def tokenise(smiles: str) -> list[str]:
    """Split a canonical SMILES into chemistry-aware tokens."""
    raise NotImplementedError


def encode(
    tokens: list[str], *, vocab: dict[str, int], max_len: int
) -> tuple[list[int], list[int]]:
    """Map tokens to ids and build the attention mask. Returns (ids, mask)."""
    raise NotImplementedError
