"""Reaction-aware tokenisation, sharing the regex used for molecules.

Shared deliberately: a product tokenised one way here and another way in ``featurisers.tokens``
would make the two subsystems disagree about what a molecule is.
"""

from __future__ import annotations


def tokenise_reaction(smiles: str) -> list[str]:
    """Tokenise a reaction side, preserving the ``.`` that separates components."""
    raise NotImplementedError
