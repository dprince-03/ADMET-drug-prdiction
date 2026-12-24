"""QED, Lipinski violations, SAscore, and the rest -- all deterministic RDKit output.

These are displayed under a "computed, not predicted" label in the UI, deliberately. Conflating
them with model predictions is the exact confusion that produced the 2024 result.

Nothing here is a model. Nothing here is ever a training target.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DrugLikeness:
    qed: float
    lipinski_violations: int  # 0-4
    sascore: float
    molecular_weight: float
    logp: float
    tpsa: float


def compute(smiles: str) -> DrugLikeness:
    """Compute, in microseconds, from the same SMILES the model receives."""
    raise NotImplementedError
