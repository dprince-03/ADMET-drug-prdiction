"""Top-k beam output -> a feasibility verdict.

Three states only: ``feasible``, ``one_step_short``, ``unknown``. There is deliberately no score
out of ten -- the model performs ONE retrosynthetic step, and a number would imply a confidence
about full synthesisability that a single step cannot support. ``unknown`` is an honest answer
and is expected often.
"""

from __future__ import annotations

from dataclasses import dataclass

from rdkit import Chem

#: Below this, the beam's best candidate is not worth reporting as anything but unknown.
MIN_CONFIDENCE = 0.1

CAVEATS = {
    "feasible": (
        "One retrosynthetic step only. Every proposed reactant is a known building block. "
        "This is not a synthesis route and says nothing about yield or conditions."
    ),
    "one_step_short": (
        "One retrosynthetic step only. The proposed reactants are chemically plausible but at "
        "least one is not a catalogued building block, so a further step would be needed."
    ),
    "unknown": (
        "The model produced no valid disconnection it was confident in. This is an honest "
        "absence of an answer, not a judgement that the molecule is hard to make."
    ),
}


@dataclass(frozen=True)
class FeasibilityVerdict:
    verdict: str  # "feasible" | "one_step_short" | "unknown"
    reactants: list[str]
    caveat: str


@dataclass(frozen=True)
class Candidate:
    """One beam entry: a proposed reactant set and the model's confidence in it."""

    reactants: str
    score: float


def _valid(smiles: str) -> bool:
    molecule = Chem.MolFromSmiles(smiles)
    return molecule is not None and molecule.GetNumAtoms() > 0


def score_beam(
    candidates: list[Candidate],
    *,
    building_blocks: frozenset[str] | None = None,
    min_confidence: float = MIN_CONFIDENCE,
) -> FeasibilityVerdict:
    """The best valid candidate, graded against the building-block catalogue.

    An invalid SMILES in the beam is skipped rather than returned. Seq2seq decoders emit
    unparseable strings at a measurable rate, and handing one to a chemist as a proposed reactant
    would discredit every other output.
    """
    catalogue = building_blocks or frozenset()

    # 13-FEASIBILITY section 6 scans the WHOLE beam for a fully purchasable candidate before
    # settling for a merely plausible one. Judging only the top-scoring valid candidate -- which
    # an earlier version of this function did -- would report one_step_short whenever the best
    # candidate needs further synthesis and the third-best is sitting in a catalogue.
    best_plausible: list[str] | None = None

    for candidate in sorted(candidates, key=lambda item: item.score, reverse=True):
        if candidate.score < min_confidence:
            break
        parts = [part for part in candidate.reactants.split(".") if part]
        if not parts or not all(_valid(part) for part in parts):
            # Decoders emit unparseable strings at a measurable rate, and handing one to a
            # chemist as a proposed reactant would discredit every other output.
            continue

        canonical = [str(Chem.MolToSmiles(Chem.MolFromSmiles(part))) for part in parts]
        if catalogue and all(part in catalogue for part in canonical):
            return FeasibilityVerdict(
                verdict="feasible", reactants=canonical, caveat=CAVEATS["feasible"]
            )
        if best_plausible is None:
            best_plausible = canonical

    if best_plausible is not None:
        return FeasibilityVerdict(
            verdict="one_step_short",
            reactants=best_plausible,
            caveat=CAVEATS["one_step_short"],
        )

    return FeasibilityVerdict(verdict="unknown", reactants=[], caveat=CAVEATS["unknown"])


__all__ = ["CAVEATS", "MIN_CONFIDENCE", "Candidate", "FeasibilityVerdict", "score_beam"]
