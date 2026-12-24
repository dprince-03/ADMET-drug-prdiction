"""Top-k accuracy, invalid rate, coverage. Reported together, never selectively."""

from __future__ import annotations


def top_k_accuracy(predictions: list[list[str]], truths: list[str], *, k: int) -> float:
    raise NotImplementedError


def invalid_rate(predictions: list[list[str]]) -> float:
    """Fraction of beam candidates RDKit rejects. A rising rate means the decoder is degrading."""
    raise NotImplementedError
