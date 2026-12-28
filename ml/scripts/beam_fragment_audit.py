"""Did the beam-termination fix go all the way, or only most of the way?

    python -I scripts/beam_fragment_audit.py --limit 800

Exit 0 if the residual single-fragment top-1 predictions are a RANKING problem, 4 if the search
still looks truncated, 2 on an input error.

THE QUESTION. 77% of USPTO-50k targets have two reactants. Before the fix, 12% of top-1 beams
contained a `.`; after, 65%. That is a large correction, and a large correction is not the same as
a complete one -- roughly 12 points of targets still receive a single-fragment top-1 against a
two-fragment reference, and the old bug was precisely one that produced single-fragment answers.

Two causes, needing opposite responses, and one observable separates them. For the targets whose
reference has two fragments but whose top-1 has one, ask whether a two-fragment candidate appears
ANYWHERE in the ten beams:

  - usually present  -> the search explores two-fragment answers and ranks them below a
                        single-fragment one. A RANKING problem: length normalisation's alpha, or
                        the model's own probabilities. The decode is complete.
  - usually absent   -> the search is still not reaching them, so top-k remains partly a decoder
                        artefact rather than a measure of the model.

This matters because the old rule defeated its own length normalisation: `Beam.score` existed to
stop the search preferring one-reactant answers, and the stopping condition overrode it. A fix
that merely moved the number is not evidence the mechanism is sound.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import torch

from admet.feasibility.beam import beam_search
from admet.feasibility.dataset import load_split, make_loader
from admet.feasibility.eval import canonical_reactants
from admet.feasibility.lit_module import RetrosynthesisModule
from admet.feasibility.vocab import ReactionVocab

#: Below this share of the residual cases carrying a multi-fragment candidate somewhere in the
#: beam, the search is still failing to reach them rather than merely mis-ranking them.
RANKING_NOT_TRUNCATION = 0.50
TRUNCATED = 4


def audit(
    checkpoint: Path, vocab_path: Path, reactions: Path, *, split: str, limit: int, width: int
) -> dict[str, object]:
    vocab = ReactionVocab.load(str(vocab_path))
    module = RetrosynthesisModule.load_from_checkpoint(str(checkpoint), vocab=vocab)
    module.eval()

    frame = load_split(str(reactions), split)
    if limit > 0:
        frame = frame.head(limit)
    targets = [str(value) for value in frame["reactants"]]

    predictions: list[list[str]] = []
    loader = make_loader(frame, vocab, batch_size=16, num_workers=0)
    with torch.no_grad():
        for batch in loader:
            beams = beam_search(
                module.model,
                batch["source"].to(module.device),
                batch["source_lengths"],
                vocab,
                width=width,
            )
            predictions.extend([vocab.decode(beam.tokens) for beam in row] for row in beams)

    multi_targets = 0
    residual = 0  # multi-fragment reference, single-fragment top-1
    residual_with_multi = 0  # ... and a multi-fragment candidate somewhere in the beam
    residual_gold_in_beam = 0
    top1_multi = 0
    beam_lengths: list[int] = []

    for candidates, target in zip(predictions, targets, strict=True):
        target_multi = "." in target
        multi_targets += int(target_multi)
        top1_is_multi = "." in candidates[0]
        top1_multi += int(top1_is_multi)
        beam_lengths.append(len(candidates))
        if not (target_multi and not top1_is_multi):
            continue
        residual += 1
        if any("." in candidate for candidate in candidates[1:]):
            residual_with_multi += 1
        gold = canonical_reactants(target)
        if gold and any(canonical_reactants(candidate) == gold for candidate in candidates):
            residual_gold_in_beam += 1

    total = len(predictions)
    return {
        "checkpoint": str(checkpoint),
        "reactions": str(reactions),
        "split": split,
        "width": width,
        "n": total,
        "targets_multi_fragment": multi_targets,
        "targets_multi_fragment_rate": multi_targets / total,
        "top1_multi_fragment": top1_multi,
        "top1_multi_fragment_rate": top1_multi / total,
        "residual_cases": residual,
        "residual_rate_of_all": residual / total,
        "residual_with_multi_in_beam": residual_with_multi,
        "residual_with_multi_in_beam_rate": (residual_with_multi / residual) if residual else 0.0,
        "residual_gold_anywhere_in_beam": residual_gold_in_beam,
        "residual_gold_in_beam_rate": (residual_gold_in_beam / residual) if residual else 0.0,
        "mean_beams_returned": sum(beam_lengths) / total,
        "min_beams_returned": min(beam_lengths),
    }


def is_ranking(report: dict[str, object]) -> bool:
    return float(report["residual_with_multi_in_beam_rate"]) >= RANKING_NOT_TRUNCATION


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=Path("artifacts/feasibility_canonical/checkpoints/retro-020-0.8720.ckpt"),
    )
    parser.add_argument(
        "--vocab", type=Path, default=Path("artifacts/feasibility_canonical/vocab.json")
    )
    parser.add_argument("--reactions", type=Path, default=Path("../data/uspto/reactions.parquet"))
    parser.add_argument("--split", default="test")
    parser.add_argument("--limit", type=int, default=800, help="0 for the whole split.")
    parser.add_argument("--width", type=int, default=10)
    parser.add_argument("--out", type=Path, default=Path("results/beam_fragment_audit.json"))
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args(argv)

    for path in (args.checkpoint, args.vocab, args.reactions):
        if not path.is_file():
            print(f"missing input: {path}", file=sys.stderr)
            return 2
    try:
        report = audit(
            args.checkpoint,
            args.vocab,
            args.reactions,
            split=args.split,
            limit=args.limit,
            width=args.width,
        )
    except (FileNotFoundError, ValueError, KeyError) as exc:
        print(f"cannot audit: {exc}", file=sys.stderr)
        return 2

    print(
        f"n={report['n']}  beams returned: mean {report['mean_beams_returned']:.2f}, min {report['min_beams_returned']}"
    )
    print(
        f"targets with 2+ fragments: {report['targets_multi_fragment']} "
        f"({report['targets_multi_fragment_rate']:.1%})"
    )
    print(
        f"top-1 with 2+ fragments:   {report['top1_multi_fragment']} "
        f"({report['top1_multi_fragment_rate']:.1%})"
    )
    print(
        f"RESIDUAL (multi reference, single top-1): {report['residual_cases']} "
        f"({report['residual_rate_of_all']:.1%} of all)"
    )
    print(
        f"  ... with a multi-fragment candidate elsewhere in the beam: "
        f"{report['residual_with_multi_in_beam']} "
        f"({report['residual_with_multi_in_beam_rate']:.1%})"
    )
    print(
        f"  ... with the GOLD answer somewhere in the beam: "
        f"{report['residual_gold_anywhere_in_beam']} "
        f"({report['residual_gold_in_beam_rate']:.1%})"
    )
    verdict = "RANKING" if is_ranking(report) else "STILL TRUNCATED"
    print(f"verdict: the residual is a {verdict} problem")

    if not args.check_only:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.out}")

    return 0 if is_ranking(report) else TRUNCATED


if __name__ == "__main__":
    raise SystemExit(main())
