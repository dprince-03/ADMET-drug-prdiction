"""USPTO-50k ingestion and reaction parsing.

Reactions are split product -> reactants. Atom mapping is stripped before tokenisation: leaving
it in leaks the answer, because the mapping already states which product atom came from which
reactant.
"""

from __future__ import annotations

from pathlib import Path


def load_uspto(raw_dir: Path) -> object:
    """Parse USPTO-50k into (product, reactants) pairs with the canonical split."""
    raise NotImplementedError
