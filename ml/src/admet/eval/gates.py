"""The phase gates, as executable checks rather than prose.

Phase 1: aspirin round-trips to the configured shapes; no InChIKey in both train and test for any
of the 22 datasets; the drop log exists and each dataset's drop count is explainable.

A gate that cannot fail is not a gate, so these return findings rather than logging and continuing.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GateResult:
    name: str
    passed: bool
    detail: str


def gate_phase_one(*, config: object) -> list[GateResult]:
    """Run every phase 1 gate check and return all results, passing and failing alike."""
    raise NotImplementedError
