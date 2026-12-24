"""Beam search decoding, width 10.

Every candidate is checked for chemical validity with RDKit before it counts. An invalid SMILES
in the beam is recorded in the invalid rate, not silently dropped -- the invalid rate is one of
the reported numbers.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Candidate:
    smiles: str
    log_prob: float
    valid: bool


def beam_search(model: object, product: str, *, width: int = 10) -> list[Candidate]:
    """Return the beam, including invalid candidates flagged rather than removed."""
    raise NotImplementedError
