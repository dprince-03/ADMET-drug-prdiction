"""Beam search must not stop as soon as `width` hypotheses have finished.

**The bug this pins.** `beam_search` used to break out of the decode loop on
`len(finished) >= width`. The retrosynthesis decoder emits `<eos>` as soon as ONE reactant looks
like a complete answer, so ten short single-fragment hypotheses accumulated within a few steps and
the search stopped there, never exploring past the first reactant.

Measured on the canonical test split, same checkpoint, before and after the fix:

    top-1 beams containing a '.'   12%  ->  65%   (77% of targets have two reactants)
    top-1 exact match           0.0000  ->  0.2917
    top-10 exact match          0.0000  ->  0.5833
    invalid SMILES rate          0.650  ->  0.160

So the model was fine -- 94% validation token accuracy -- and every reported number would have
been zero. The irony is specific: `Beam.score` applies length normalisation *precisely* so the
search does not prefer one-reactant answers, and the termination condition defeated it anyway.
The ranking was right and the stopping rule threw the answer away.

**Why nothing caught it.** `admet feasibility evaluate` wrote no result file -- it printed to
stdout and exited 0 -- so the command had never been run to completion, and `beam.py`'s
termination branch had never executed against a real decoder. CLAUDE.md section 7: a unit test
that imports beam_search and checks a return value says nothing about whether the stopping rule
is reachable or right.

This test drives `beam_search` against a stub decoder whose arithmetic is fixed and known, so the
branch is exercised without a GPU or a checkpoint.
"""

from __future__ import annotations

import torch
from torch import Tensor, nn

from admet.feasibility.beam import beam_search
from admet.feasibility.vocab import SPECIALS, ReactionVocab

#: `<pad> <bos> <eos> <unk>` then three real tokens. Index 4 is "C", 5 is ".", 6 is "O".
_VOCAB = ReactionVocab(tokens=(*SPECIALS, "C", ".", "O"))
_C, _DOT = 4, 5

#: "C" is the most likely continuation and "." is a close second, so both survive pruning;
#: `<eos>` is plausible at every step and everything else is effectively impossible. A long run of
#: "C" therefore has a BETTER length-normalised score than a short hypothesis that stopped early,
#: so a correct search must keep going. "." is kept competitive deliberately: with it far behind,
#: all ten beams converge on identical all-"C" prefixes and a separator can never appear -- which
#: would make the multi-fragment test pass or fail on the stub's arithmetic rather than on the
#: stopping rule under test.
_LOGITS = [-20.0, -20.0, 0.5, -20.0, 3.0, 2.8, -20.0]


class _StubDecoder(nn.Module):
    hidden_size = 4

    def step(
        self,
        token: Tensor,
        state: tuple[Tensor, Tensor],
        feed: Tensor,
        states: Tensor,
        mask: Tensor,
    ) -> tuple[Tensor, tuple[Tensor, Tensor], Tensor]:
        del token, states, mask
        return torch.tensor([_LOGITS]), state, feed


class _StubModel(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.decoder = _StubDecoder()

    def encode(
        self, source: Tensor, lengths: Tensor
    ) -> tuple[Tensor, tuple[Tensor, Tensor], Tensor]:
        del lengths
        rows = source.size(0)
        states = torch.zeros((rows, 1, self.decoder.hidden_size))
        state = (torch.zeros((1, rows, self.decoder.hidden_size)),) * 2
        return states, state, torch.ones((rows, 1), dtype=torch.bool)


def _decode(width: int = 10, max_steps: int = 40) -> list[list[int]]:
    beams = beam_search(
        _StubModel(),  # type: ignore[arg-type]
        torch.zeros((1, 1), dtype=torch.long),
        torch.ones((1,), dtype=torch.long),
        _VOCAB,
        width=width,
        max_steps=max_steps,
    )
    return [list(beam.tokens) for beam in beams[0]]


def test_the_search_continues_past_the_first_width_finished_hypotheses() -> None:
    """The regression test proper.

    With the old `len(finished) >= width` break, `<eos>` is in the top-k at every step, so ten
    hypotheses finish within roughly ten steps and every returned beam is short. The best beam
    here must be substantially longer than that.
    """
    tokens = _decode()

    longest = max(len(beam) for beam in tokens)
    assert longest > 12, (
        f"the longest beam is {longest} tokens; the search stopped as soon as `width` "
        "hypotheses had finished rather than when none could still win"
    )


def test_the_best_beam_is_the_one_length_normalisation_prefers() -> None:
    """A long high-probability hypothesis must outrank a short one that stopped early.

    This is the property the stub's arithmetic is built around: per-token log-probability of "C"
    is better than that of `<eos>`, so averaging over more "C" tokens scores better. If the top
    beam is short, either the ranking or the stopping rule is wrong.
    """
    tokens = _decode()

    best = tokens[0]
    assert len(best) > 12, f"best beam is only {len(best)} tokens: {best}"
    assert best.count(_C) >= 10, "the best beam should be mostly the high-probability token"


def test_multi_fragment_hypotheses_remain_reachable() -> None:
    """A `.` must be able to appear, because 77% of real targets contain one.

    The decoder cannot emit a two-reactant answer if the search is cut off before a separator can
    be followed by a second fragment.
    """
    tokens = _decode()

    assert any(_DOT in beam for beam in tokens), (
        "no returned beam contains a separator; two-reactant answers are unreachable"
    )


def test_the_width_is_still_respected() -> None:
    """Fixing the stopping rule must not return more hypotheses than were asked for.

    `score_beam` reads ranks 1..width and `top_k_accuracy` reads up to k=10; a longer list would
    silently change which candidates those see.
    """
    for width in (1, 3, 10):
        tokens = _decode(width=width)
        assert len(tokens) <= width, f"width={width} returned {len(tokens)} beams"


def test_the_decode_still_terminates_on_the_step_budget() -> None:
    """The loop must remain bounded. A stopping rule that never fires is its own bug.

    The old condition was at least guaranteed to stop; the replacement must be too, so this pins
    `max_steps` as the backstop rather than trusting the score comparison to converge.
    """
    tokens = _decode(max_steps=6)

    assert tokens, "the decode returned nothing at all"
    assert max(len(beam) for beam in tokens) <= 8, "max_steps did not bound the decode"
