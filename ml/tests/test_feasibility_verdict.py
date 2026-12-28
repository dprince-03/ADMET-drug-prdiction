"""The three-way feasibility verdict: its scale, its buckets, and its pre-registered bars.

Why this file exists. `score_beam` had a confidence floor of 0.1 compared against
`Beam.score()`, which returns a length-normalised LOG-probability and is therefore always
negative. Every candidate failed the floor, the loop broke on the first one, and the function
returned `unknown` for every molecule in existence -- including molecules whose every reactant
was purchasable.

Nothing caught it for three days, for two reasons that are both CLAUDE.md sections:

- section 7: `score_beam` was called from tests ONLY. Nothing in `src/`, `serve/` or the CLI
  invoked it. Deleting its body would have broken no pipeline.
- section 7c: every existing test invented a confidence on a 0-1 scale that no real caller could
  produce, so the tests agreed with each other and with nothing else. And stuck-on-`unknown` is
  the hardest failure of all to notice, because 13-FEASIBILITY says `unknown` is an honest answer
  expected often -- so a 100% unknown rate reads as the design working as intended.

The fix is a named scale (`Candidate.confidence`) and one conversion function
(`candidates_from_beam`). These tests drive that conversion from a REAL `Beam`, which is the
thing no previous test did.
"""

from __future__ import annotations

import math

import pytest

from admet.feasibility.beam import BEAM_WIDTH, Beam
from admet.feasibility.scoring import (
    CAVEATS,
    MAX_BEAM_RANK,
    MIN_CONFIDENCE,
    UNKNOWN_RATE_DISCLOSE,
    UNKNOWN_RATE_SHIP,
    Candidate,
    candidates_from_beam,
    score_beam,
)
from admet.feasibility.vocab import build_vocab


@pytest.fixture
def vocab():
    return build_vocab(["CCO.CCN", "CCO", "CCN", "CC(=O)O"])


def _beam(vocab, smiles: str, *, logprob: float) -> Beam:
    """A finished hypothesis that decodes back to `smiles`."""
    return Beam(tokens=tuple(vocab.encode(smiles)), logprob=logprob)


# ── the scale ─────────────────────────────────────────────────────────────────────
def test_a_real_beam_score_is_always_negative_so_a_probability_floor_cannot_see_it() -> None:
    """The decisive property. `logprob` <= 0 and length > 0, so `score()` <= 0 < MIN_CONFIDENCE.

    If this ever fails, `Beam.score` has changed scale and `candidates_from_beam` must change
    with it.
    """
    for logprob in (-0.1, -3.2, -20.0, -120.0):
        beam = Beam(tokens=(1, 4, 5, 9, 2), logprob=logprob)
        assert beam.score() < 0.0
        assert beam.score() < MIN_CONFIDENCE


def test_candidates_from_beam_puts_confidence_on_the_documented_scale(vocab) -> None:
    """(0, 1]: the geometric mean of the per-token probabilities."""
    beams = [_beam(vocab, "CCO.CCN", logprob=-3.2), _beam(vocab, "CCO", logprob=-0.5)]

    candidates = candidates_from_beam(beams, vocab)

    assert len(candidates) == 2
    for candidate in candidates:
        assert 0.0 < candidate.confidence <= 1.0
    # exp of the length-normalised logprob, not of the raw sum.
    expected = math.exp(beams[0].logprob / len(beams[0].tokens))
    assert candidates[0].confidence == pytest.approx(expected)


def test_the_conversion_is_what_rescues_a_purchasable_candidate_from_unknown(vocab) -> None:
    """The regression test for the bug itself.

    Same beam, same catalogue, same threshold. Raw `Beam.score()` -> `unknown`; the converted
    confidence -> `feasible`. A fully purchasable one-step route being reported as "no answer" is
    the user-visible shape of the defect.
    """
    beam = _beam(vocab, "CCO.CCN", logprob=-3.2)
    catalogue = frozenset({"CCO", "CCN"})

    raw = score_beam(
        [Candidate(reactants="CCO.CCN", confidence=beam.score())], building_blocks=catalogue
    )
    converted = score_beam(candidates_from_beam([beam], vocab), building_blocks=catalogue)

    assert raw.verdict == "unknown", "the log-scale value must still fail the floor"
    assert converted.verdict == "feasible"
    assert converted.reactants == ["CCO", "CCN"]


# ── the buckets ───────────────────────────────────────────────────────────────────
def test_all_three_buckets_are_reachable_from_real_beams(vocab) -> None:
    """A three-way verdict that can only ever return one value is not a three-way verdict."""
    confident = _beam(vocab, "CCO.CCN", logprob=-3.2)
    unconfident = _beam(vocab, "CCO.CCN", logprob=-40.0)

    feasible = score_beam(
        candidates_from_beam([confident], vocab), building_blocks=frozenset({"CCO", "CCN"})
    )
    short = score_beam(candidates_from_beam([confident], vocab), building_blocks=frozenset())
    unknown = score_beam(
        candidates_from_beam([unconfident], vocab), building_blocks=frozenset({"CCO", "CCN"})
    )

    assert (feasible.verdict, short.verdict, unknown.verdict) == (
        "feasible",
        "one_step_short",
        "unknown",
    )


def test_the_confidence_floor_still_binds_after_the_rescale(vocab) -> None:
    """The floor must reject something, or it is decoration.

    A floor that nothing fails is as useless as one that everything fails -- the bug was the
    second kind, and over-correcting into the first would be just as invisible.
    """
    hopeless = _beam(vocab, "CCO.CCN", logprob=-40.0)
    (candidate,) = candidates_from_beam([hopeless], vocab)

    assert candidate.confidence < MIN_CONFIDENCE
    assert score_beam([candidate], building_blocks=frozenset({"CCO", "CCN"})).verdict == "unknown"


def test_the_whole_beam_is_scanned_for_a_purchasable_candidate(vocab) -> None:
    """13-FEASIBILITY section 6: a catalogued candidate at rank 3 beats a plausible one at rank 1."""
    beams = [
        _beam(vocab, "CC(=O)O", logprob=-1.0),
        _beam(vocab, "CCO", logprob=-2.0),
        _beam(vocab, "CCN", logprob=-3.0),
    ]

    verdict = score_beam(candidates_from_beam(beams, vocab), building_blocks=frozenset({"CCN"}))

    assert verdict.verdict == "feasible"
    assert verdict.reactants == ["CCN"]


def test_a_candidate_past_max_rank_is_not_considered(vocab) -> None:
    """`max_rank` has to actually truncate, or the beam width is a suggestion."""
    beams = [_beam(vocab, "CCO", logprob=-1.0), _beam(vocab, "CCN", logprob=-2.0)]

    verdict = score_beam(
        candidates_from_beam(beams, vocab), building_blocks=frozenset({"CCN"}), max_rank=1
    )

    assert verdict.verdict == "one_step_short", "the catalogued candidate sits at rank 2"
    assert verdict.reactants == ["CCO"]


# ── the pre-registration ──────────────────────────────────────────────────────────
def test_the_preregistered_unknown_bars_are_pinned() -> None:
    """Declared 2026-12-28, before any verdict rate was measured. See 13-FEASIBILITY.

    Pinned so that a later disappointing rate cannot be accommodated by moving the bar, which is
    the failure mode pre-registration exists to prevent.
    """
    assert UNKNOWN_RATE_SHIP == 0.30
    assert UNKNOWN_RATE_DISCLOSE == 0.60
    assert UNKNOWN_RATE_SHIP < UNKNOWN_RATE_DISCLOSE < 1.0


def test_the_bars_are_reachable_in_both_directions() -> None:
    """A criterion that cannot fail is not a criterion -- and this one WAS failing.

    Before the rescale the unknown rate was 1.0, which is above DISCLOSE: the verdict would not
    have shipped. That is the reachable failure, and it was the actual state of the code.
    """
    assert UNKNOWN_RATE_DISCLOSE < 1.0, "a 100% unknown rate must fail the bar"
    assert UNKNOWN_RATE_SHIP >= 0.0, "a 0% unknown rate must pass it"


def test_max_beam_rank_is_the_beam_width() -> None:
    """Scanning fewer ranks than the decoder returns would discard candidates silently."""
    assert MAX_BEAM_RANK == BEAM_WIDTH == 10


# ── the empty-decode guard ────────────────────────────────────────────────────────
def test_an_empty_evaluation_still_produces_a_flawless_looking_metrics_object() -> None:
    """The defect `verify_decode` exists to catch, pinned so it cannot be forgotten.

    `top_k_accuracy([], [])` is not an error. It returns top-1 through top-10 at 0.0000 and an
    `invalid_rate` of 0.0000 -- a PERFECT validity score for having decoded nothing. Reported,
    that reads as "the model scored zero", which is a result. It is not one.
    """
    from admet.feasibility.eval import top_k_accuracy

    metrics = top_k_accuracy([], [])

    assert metrics.n_examples == 0
    assert set(metrics.top_k.values()) == {0.0}
    assert metrics.invalid_rate == 0.0, "zero invalid out of zero candidates looks perfect"


def test_verify_decode_passes_a_well_formed_decode() -> None:
    """The case it must PASS. A guard stuck on raise is as broken as no guard."""
    from admet.feasibility.eval import verify_decode

    verify_decode([["CCO", "CCN"], ["CC(=O)O", "CCO"]], ["CCO", "CCN"], width=10)


@pytest.mark.parametrize(
    ("predictions", "targets", "expected"),
    [
        ([], [], "no targets"),
        ([], ["CCO"], "returned no beams"),
        ([["CCO"]], ["CCO", "CCN"], "dropped rows"),
        ([["CCO"], []], ["CCO", "CCN"], "empty beam"),
        ([["", "  "], ["", ""]], ["CCO", "CCN"], "only blank strings"),
        ([["a", "b", "c"]], ["CCO"], "wider than the requested width"),
    ],
    ids=[
        "no targets at all",
        "no beams for the targets",
        "fewer beams than targets",
        "one beam is empty",
        "every candidate is blank",
        "beams wider than the width asked for",
    ],
)
def test_verify_decode_rejects_each_way_a_decode_can_be_hollow(
    predictions: list[list[str]], targets: list[str], expected: str
) -> None:
    """Each branch separately: a guard that only catches the obvious case is a partial guard."""
    from admet.feasibility.eval import EmptyDecodeError, verify_decode

    with pytest.raises(EmptyDecodeError, match=expected):
        verify_decode(predictions, targets, width=2)


def test_the_verdict_is_reached_by_the_pipeline_not_only_by_tests() -> None:
    """CLAUDE.md section 7: `score_beam` was called from tests ONLY for three days.

    This asserts the production path imports it. Deleting `score_beam`'s body should break the
    evaluation, not merely some unit tests.
    """
    import inspect

    from admet.feasibility import train

    source = inspect.getsource(train.evaluate_retrosynthesis)
    assert "score_beam(" in source, "the evaluation must compute the verdict it promises"
    assert "candidates_from_beam(" in source, "and it must convert the scale on the way in"
    assert "verify_decode(" in source, "and it must check the decode before reporting it"


# --------------------------------------------------------------------------------------------
# The two-way verdict. Added 2026-12-28 after the catalogue ceiling was measured.
#
# `one_step_short` asserts "checked against a catalogue, at least one fragment missing". With no
# catalogue nothing is checked, so returning it is a purchasability claim no code evaluated -- and
# it was returned for 4,894 of 4,907 test products, each carrying that caveat.
# --------------------------------------------------------------------------------------------


def test_without_a_catalogue_the_verdict_does_not_claim_a_check_that_never_ran() -> None:
    """The shipping configuration. No catalogue means no purchasability claim."""
    candidates = [Candidate(reactants="CCO.CCN", confidence=0.6)]

    verdict = score_beam(candidates)

    assert verdict.verdict == "route_proposed"
    assert "no purchasability check was performed" in verdict.caveat
    assert "not a catalogued building block" not in verdict.caveat


def test_with_a_catalogue_the_three_way_distinction_is_preserved() -> None:
    """The must-pass case for the other branch: supplying a catalogue must still grade against it.

    If this failed, the two-way change would have silently removed the `feasible` capability
    rather than stopping it from being misreported.
    """
    candidates = [Candidate(reactants="CCO.CCN", confidence=0.6)]

    stocked = score_beam(candidates, building_blocks=frozenset({"CCO", "CCN"}))
    partial = score_beam(candidates, building_blocks=frozenset({"CCO"}))

    assert stocked.verdict == "feasible"
    assert partial.verdict == "one_step_short"
    assert "not a catalogued building block" in partial.caveat


def test_unknown_is_unchanged_by_the_two_way_move() -> None:
    """An honest absence stays an honest absence in both configurations."""
    hopeless = [Candidate(reactants="this-is-not-a-molecule", confidence=0.9)]

    assert score_beam(hopeless).verdict == "unknown"
    assert score_beam(hopeless, building_blocks=frozenset({"CCO"})).verdict == "unknown"


def test_every_verdict_string_has_a_caveat() -> None:
    """A verdict with no caveat reaches a user as a bare claim.

    Pinned rather than assumed, because adding a fourth verdict string without a matching caveat
    would raise KeyError at serve time -- in the branch least likely to be exercised in testing.
    """
    for name in ("feasible", "one_step_short", "route_proposed", "unknown"):
        assert name in CAVEATS, f"{name} has no caveat"
        assert CAVEATS[name].strip(), f"{name} has an empty caveat"
