"""Top-k beam output -> a feasibility verdict.

Three states only: ``feasible``, ``one_step_short``, ``unknown``. There is deliberately no score
out of ten -- the model performs ONE retrosynthetic step, and a number would imply a confidence
about full synthesisability that a single step cannot support. ``unknown`` is an honest answer
and is expected often.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FeasibilityVerdict:
    verdict: str  # "feasible" | "one_step_short" | "unknown"
    reactants: list[str]
    caveat: str


def score_beam(candidates: list[object]) -> FeasibilityVerdict:
    raise NotImplementedError
