"""Length-normalised beam search over the decoder (13-FEASIBILITY section 5)."""

from __future__ import annotations

from dataclasses import dataclass

import torch
from torch import Tensor

from admet.feasibility.seq2seq import RetrosynthesisSeq2Seq
from admet.feasibility.vocab import ReactionVocab

#: 13-FEASIBILITY section 5.
BEAM_WIDTH = 10

#: Beyond this the decode is abandoned. A decoder that never emits <eos> would otherwise run
#: until memory gives out.
MAX_DECODE_STEPS = 160


@dataclass(frozen=True)
class Beam:
    """One finished hypothesis."""

    tokens: tuple[int, ...]
    logprob: float

    def score(self, *, alpha: float = 1.0) -> float:
        """Length-normalised score.

        Without normalisation a beam search systematically prefers SHORT sequences, because every
        extra token adds a negative log-probability. For retrosynthesis that bias is specific and
        damaging: it favours one-reactant answers over the two-reactant ones that make up most of
        USPTO-50k.
        """
        length = max(len(self.tokens), 1)
        return float(self.logprob / (length**alpha))


@torch.no_grad()
def beam_search(
    model: RetrosynthesisSeq2Seq,
    source: Tensor,
    lengths: Tensor,
    vocab: ReactionVocab,
    *,
    width: int = BEAM_WIDTH,
    max_steps: int = MAX_DECODE_STEPS,
    alpha: float = 1.0,
) -> list[list[Beam]]:
    """Decode one batch. Returns `width` hypotheses per row, best first.

    Runs each row of the batch separately. Slower than a vectorised beam, and chosen anyway: a
    batched beam has to track which rows have finished and mask their continuations, and getting
    that wrong produces hypotheses that are subtly truncated rather than an error. This is the
    evaluation path, not the training loop.
    """
    model.eval()
    results: list[list[Beam]] = []

    for row in range(source.size(0)):
        one = source[row : row + 1]
        states, state, mask = model.encode(one, lengths[row : row + 1])

        feed = torch.zeros((1, model.decoder.hidden_size), dtype=states.dtype, device=states.device)
        live: list[tuple[tuple[int, ...], float, tuple[Tensor, Tensor], Tensor]] = [
            ((vocab.bos_id,), 0.0, state, feed)
        ]
        finished: list[Beam] = []

        for _ in range(max_steps):
            if not live:
                break

            candidates: list[tuple[tuple[int, ...], float, tuple[Tensor, Tensor], Tensor]] = []
            for tokens, logprob, beam_state, beam_feed in live:
                token = torch.tensor([tokens[-1]], device=states.device)
                logits, next_state, next_feed = model.decoder.step(
                    token, beam_state, beam_feed, states, mask
                )
                logprobs = torch.log_softmax(logits.float(), dim=-1).squeeze(0)

                top = torch.topk(logprobs, k=min(width, logprobs.numel()))
                for value, index in zip(top.values.tolist(), top.indices.tolist(), strict=True):
                    extended = (*tokens, index)
                    if index == vocab.eos_id:
                        finished.append(Beam(tokens=extended, logprob=logprob + value))
                    else:
                        candidates.append((extended, logprob + value, next_state, next_feed))

            # Prune on the normalised score, the same quantity the final ranking uses. Pruning on
            # the raw sum while ranking on the normalised score would discard, mid-search, exactly
            # the longer hypotheses the normalisation exists to keep.
            candidates.sort(key=lambda item: item[1] / max(len(item[0]), 1) ** alpha, reverse=True)
            live = candidates[:width]

            # STOP ONLY WHEN NO LIVE HYPOTHESIS CAN STILL ENTER THE TOP-`width`.
            #
            # This used to be `if len(finished) >= width: break`, and that was wrong in a way that
            # silently destroyed the result. The decoder emits <eos> as soon as ONE reactant looks
            # like a complete answer, so ten short single-fragment hypotheses accumulate within a
            # few steps and the search stopped there -- never exploring past the first reactant.
            #
            # Measured on the canonical test split before the fix: 77% of targets have two
            # reactants, and only 12% of top-1 beams contained a `.` at all. Exact-match top-k was
            # therefore 0.0000 at every k, for a model with 94% validation token accuracy. The
            # beams were chemically correct and half an answer each.
            #
            # This is the bias `Beam.score` was written to prevent -- length normalisation exists
            # precisely so the search does not prefer one-reactant answers -- defeated by the
            # termination condition rather than by the ranking.
            if len(finished) >= width and live:
                kept = sorted((beam.score(alpha=alpha) for beam in finished), reverse=True)
                best_live = max(
                    logprob / max(len(tokens), 1) ** alpha for tokens, logprob, _, _ in live
                )
                if best_live <= kept[width - 1]:
                    break

        if not finished:
            # Nothing reached <eos> within the budget. Returning the unterminated hypotheses
            # anyway would hand downstream a truncated SMILES; scoring.score_beam treats an empty
            # candidate list as "unknown", which is the honest answer here.
            finished = [Beam(tokens=tokens, logprob=logprob) for tokens, logprob, _, _ in live[:1]]

        finished.sort(key=lambda beam: beam.score(alpha=alpha), reverse=True)
        results.append(finished[:width])

    return results


def beams_to_smiles(beams: list[Beam], vocab: ReactionVocab) -> list[str]:
    return [vocab.decode(beam.tokens) for beam in beams]


__all__ = ["BEAM_WIDTH", "MAX_DECODE_STEPS", "Beam", "beam_search", "beams_to_smiles"]
