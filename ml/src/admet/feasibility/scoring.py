"""Top-k beam output -> a feasibility verdict.

Three states where a building-block catalogue is supplied -- ``feasible``, ``one_step_short``,
``unknown`` -- and two where none is: ``route_proposed`` and ``unknown``. The two-way form is what
ships, because no in-stock catalogue with verifiable provenance is wired in; see ADR-0016. There
is deliberately no score
out of ten -- the model performs ONE retrosynthetic step, and a number would imply a confidence
about full synthesisability that a single step cannot support. ``unknown`` is an honest answer
and is expected often.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from rdkit import Chem

from admet.feasibility.beam import BEAM_WIDTH, Beam
from admet.feasibility.vocab import ReactionVocab

#: The confidence floor, on the scale `Candidate.confidence` documents: the geometric-mean
#: per-token probability, in (0, 1]. 0.10 therefore means "the decoder averaged at least a 10%
#: probability on each token it emitted", equivalently a length-normalised log-probability of
#: ln(0.10) = -2.303 or better.
#:
#: THE SCALE IS THE WHOLE POINT. Until 2026-12-28 this constant was compared against
#: `Beam.score()`, which returns `logprob / length` and is therefore ALWAYS NEGATIVE. Every
#: candidate failed `score < 0.1`, `score_beam` broke out of its loop on the first one, and the
#: function returned `unknown` for every molecule -- including one whose reactants were all
#: purchasable. It was never caught because `score_beam` was called from tests only, and every
#: test invented a score on a 0-1 scale that no caller would ever have produced.
#:
#: Stuck on `unknown` is the worst possible failure to detect, because the docs say `unknown` is
#: an honest answer expected often, so 100% unknown reads as the design working. CLAUDE.md
#: section 7c: a checker stuck on one answer looks identical from outside to a working one.
MIN_CONFIDENCE = 0.1

#: How deep into the beam a candidate may sit and still be considered. 13-FEASIBILITY section 6
#: scans the WHOLE beam for a fully purchasable candidate before settling for a plausible one,
#: so this is the beam width, not 1.
MAX_BEAM_RANK = BEAM_WIDTH

#: Pre-registered 2026-12-28, before any verdict rate was measured: how much `unknown` the
#: three-way flag can carry and still be worth showing a user.
#:
#: At or below SHIP, the verdict ships as-is. Between SHIP and DISCLOSE it ships only with the
#: unknown rate displayed on every verdict, because a flag that abstains a third of the time is
#: still useful only if the user knows that. Above DISCLOSE the verdict does not ship: it is a
#: no-op dressed as an answer.
#:
#: This is a REACHABLE failure, and it was failing: the scale bug above put the rate at 100%.
UNKNOWN_RATE_SHIP = 0.30
UNKNOWN_RATE_DISCLOSE = 0.60

CAVEATS = {
    "feasible": (
        "One retrosynthetic step only. Every proposed reactant is a known building block. "
        "This is not a synthesis route and says nothing about yield or conditions."
    ),
    "one_step_short": (
        "One retrosynthetic step only. The proposed reactants are chemically plausible but at "
        "least one is not a catalogued building block, so a further step would be needed."
    ),
    # The shipping configuration, because no in-stock catalogue is wired in. Saying
    # `one_step_short` here would assert that a fragment was CHECKED against a catalogue and found
    # missing -- a purchasability claim nothing evaluated. This caveat says only what was actually
    # determined: the fragments parse as molecules and the model was confident. See ADR-0016.
    "route_proposed": (
        "One retrosynthetic step only. Every proposed reactant parses as a real molecule and the "
        "model was confident, but no purchasability check was performed -- whether these are in "
        "stock is not known."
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
    """One beam entry: a proposed reactant set and the model's confidence in it.

    `confidence` is the geometric-mean per-token probability, in (0, 1]. The field is named for
    the quantity rather than called `score`, because `score` is also the name of the method on
    `Beam` that returns a length-normalised LOG-probability -- a different scale, always
    negative, and passing one where the other was expected is the bug recorded on
    `MIN_CONFIDENCE`. Build these with `candidates_from_beam`, not by hand.
    """

    reactants: str
    confidence: float


def candidates_from_beam(beams: list[Beam], vocab: ReactionVocab) -> list[Candidate]:
    """Decoded beams -> candidates, converting log-probability to probability once, here.

    `exp` of a length-normalised log-probability is the geometric mean of the per-token
    probabilities, which is the scale `MIN_CONFIDENCE` is expressed on and the only scale on
    which a fixed threshold is meaningful across sequences of different lengths.

    This function exists so that no caller has to know that, and so there is exactly one place
    where the conversion can be wrong.
    """
    return [
        Candidate(reactants=vocab.decode(beam.tokens), confidence=math.exp(beam.score()))
        for beam in beams
    ]


def _valid(smiles: str) -> bool:
    molecule = Chem.MolFromSmiles(smiles)
    return molecule is not None and molecule.GetNumAtoms() > 0


def score_beam(
    candidates: list[Candidate],
    *,
    building_blocks: frozenset[str] | None = None,
    min_confidence: float = MIN_CONFIDENCE,
    max_rank: int = MAX_BEAM_RANK,
) -> FeasibilityVerdict:
    """The best valid candidate, graded against the building-block catalogue.

    An invalid SMILES in the beam is skipped rather than returned. Seq2seq decoders emit
    unparseable strings at a measurable rate, and handing one to a chemist as a proposed reactant
    would discredit every other output.

    The pre-registered bucket rule, over ranks 1..`max_rank` ordered by confidence descending:

    - `feasible`        -- some candidate at or above `min_confidence` parses AND is wholly in
                           the catalogue
    - `one_step_short`  -- no such candidate, but some candidate at or above `min_confidence`
                           parses
    - `unknown`         -- otherwise

    `candidates` must carry confidences on `Candidate.confidence`'s scale; see `MIN_CONFIDENCE`
    for what happened when they did not.
    """
    catalogue = building_blocks or frozenset()

    # 13-FEASIBILITY section 6 scans the WHOLE beam for a fully purchasable candidate before
    # settling for a merely plausible one. Judging only the top-scoring valid candidate -- which
    # an earlier version of this function did -- would report one_step_short whenever the best
    # candidate needs further synthesis and the third-best is sitting in a catalogue.
    best_plausible: list[str] | None = None

    ranked = sorted(candidates, key=lambda item: item.confidence, reverse=True)[:max_rank]
    for candidate in ranked:
        if candidate.confidence < min_confidence:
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
        # TWO-WAY WHEN THERE IS NO CATALOGUE, and the distinction is not cosmetic.
        #
        # `one_step_short` means "checked against a catalogue, at least one fragment missing".
        # With no catalogue nothing was checked, so returning it would be a claim about
        # purchasability that no code evaluated -- and it was returned for 4,894 of 4,907 test
        # products on 2026-12-28, each carrying a caveat asserting a check that never ran.
        #
        # Measured the same day: with the project's stand-in catalogue, 0 of 2,000 GROUND-TRUTH
        # reactant sets are wholly catalogued, so `feasible` is unreachable even for a perfect
        # prediction (scripts/catalogue_ceiling.py). A free in-stock catalogue with a pinned,
        # verifiable download could not be confirmed to exist, so the honest verdict is two-way
        # with labels that say what was determined, not three-way with one bucket dead and
        # another mislabelled.
        # `building_blocks is None`, not `if catalogue` -- an EMPTY frozenset is a catalogue that
        # was supplied and checked, and "nothing is stocked" honestly supports one_step_short.
        # Truthiness collapses the two, since `catalogue = building_blocks or frozenset()` makes an
        # empty catalogue indistinguishable from an absent one, and that is the whole distinction
        # this verdict turns on.
        verdict = "route_proposed" if building_blocks is None else "one_step_short"
        return FeasibilityVerdict(
            verdict=verdict,
            reactants=best_plausible,
            caveat=CAVEATS[verdict],
        )

    return FeasibilityVerdict(verdict="unknown", reactants=[], caveat=CAVEATS["unknown"])


__all__ = [
    "CAVEATS",
    "MAX_BEAM_RANK",
    "MIN_CONFIDENCE",
    "UNKNOWN_RATE_DISCLOSE",
    "UNKNOWN_RATE_SHIP",
    "Candidate",
    "FeasibilityVerdict",
    "candidates_from_beam",
    "score_beam",
]
