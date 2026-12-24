"""Per-endpoint applicability domain by ECFP4 Tanimoto similarity (ADR-0010).

Banded in / edge / out, with the threshold calibrated per training fold rather than fixed
globally -- an endpoint trained on 475 molecules and one trained on 13,130 do not have
comparable notions of "similar". The Tanimoto value is surfaced to the user, not just the band.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DomainVerdict:
    band: str  # "in" | "edge" | "out"
    similarity: float  # max Tanimoto to that endpoint's training fold


def calibrate(dataset: str, *, train_fingerprints: object) -> dict[str, float]:
    """Compute this endpoint's band thresholds from its own training fold."""
    raise NotImplementedError


def assess(smiles: str, *, dataset: str) -> DomainVerdict:
    """Place a query molecule in one of the three bands."""
    raise NotImplementedError
