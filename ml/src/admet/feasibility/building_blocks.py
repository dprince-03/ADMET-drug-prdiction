"""Purchasable building-block matching.

A proposed reactant that is purchasable makes a route one step short of done; one that is not
leaves the question open. Matching is by InChIKey against the block catalogue, not by name.
"""

from __future__ import annotations


def is_purchasable(smiles: str) -> bool:
    """True if this structure appears in the building-block catalogue."""
    raise NotImplementedError
