"""Retrosynthesis evaluation: top-k accuracy and the invalid-SMILES rate.

The invalid rate is reported alongside accuracy, never instead of it. 13-FEASIBILITY section 7:
it is what reveals whether the decoder learned chemistry or learned to emit plausible-looking
strings, and a model with respectable top-1 and a 30% invalid rate is a different object from one
with the same top-1 and a 2% rate.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field

from rdkit import Chem, RDLogger

logger = logging.getLogger(__name__)

TOP_K = (1, 3, 5, 10)


@dataclass
class RetroMetrics:
    """Top-k exact match, plus the decoder's validity."""

    top_k: dict[int, float] = field(default_factory=dict)
    invalid_rate: float = 0.0
    n_examples: int = 0
    n_candidates: int = 0
    #: How many test products landed in each of the three product-facing buckets. Empty when the
    #: verdict was not computed. Carried here so the verdict distribution is reported from the
    #: same decode as top-k, rather than from a second run that could differ.
    verdict_counts: dict[str, int] = field(default_factory=dict)
    #: Where the building-block catalogue came from, or None. The `feasible` bucket is meaningless
    #: without this: with no catalogue nothing is purchasable and every parsing candidate is
    #: `one_step_short` by construction.
    catalogue: str | None = None

    @property
    def unknown_rate(self) -> float:
        """The fraction of products the verdict declined to answer for.

        This is what `UNKNOWN_RATE_SHIP` and `UNKNOWN_RATE_DISCLOSE` are measured against.
        """
        total = sum(self.verdict_counts.values())
        return self.verdict_counts.get("unknown", 0) / total if total else 0.0

    def as_dict(self) -> dict[str, float | int | str | None]:
        flat: dict[str, float | int | str | None] = {
            f"top_{k}": value for k, value in sorted(self.top_k.items())
        }
        flat["invalid_rate"] = self.invalid_rate
        flat["n_examples"] = self.n_examples
        flat["n_candidates"] = self.n_candidates
        for bucket in ("feasible", "one_step_short", "unknown"):
            flat[f"verdict_{bucket}"] = self.verdict_counts.get(bucket, 0)
        flat["unknown_rate"] = self.unknown_rate
        flat["catalogue"] = self.catalogue
        return flat

    def __str__(self) -> str:
        parts = [f"top-{k} {value:.4f}" for k, value in sorted(self.top_k.items())]
        text = f"{' | '.join(parts)} | invalid {self.invalid_rate:.4f} (n={self.n_examples})"
        if self.verdict_counts:
            buckets = " ".join(
                f"{name} {self.verdict_counts.get(name, 0)}"
                for name in ("feasible", "one_step_short", "unknown")
            )
            text += f" | verdicts: {buckets} (unknown {self.unknown_rate:.1%})"
        return text


class EmptyDecodeError(RuntimeError):
    """The decode produced nothing, or nothing of the expected shape."""


def verify_decode(predictions: list[list[str]], targets: list[str], *, width: int) -> None:
    """Raise unless the decode actually produced beams of the expected shape.

    **Why this exists.** `top_k_accuracy([], [])` returns a perfectly well-formed object:
    top-1 through top-10 all 0.0000, `invalid_rate` 0.0000, `n_examples` 0 -- a PERFECT validity
    score for having decoded nothing at all. Fed to a reporter it reads as "the model scored
    zero", which is a result, rather than "no evaluation happened", which is not. That is the
    `eval applicability` failure exactly: a call that returned, an artefact that is structurally
    empty, and an exit status of 0 (CLAUDE.md section 7b).

    Checked here rather than at the call site so it cannot be skipped by a second caller.

    Raises:
        EmptyDecodeError: with what was found, not merely that something was wrong.
    """
    if not targets:
        raise EmptyDecodeError(
            "no targets to evaluate: the split selected zero rows. An all-zero top-k over zero "
            "examples is not a score."
        )
    if not predictions:
        raise EmptyDecodeError(
            f"the decode returned no beams for any of {len(targets)} targets. Exit status is not "
            "evidence that decoding happened."
        )
    if len(predictions) != len(targets):
        raise EmptyDecodeError(
            f"{len(predictions)} beams for {len(targets)} targets; the decode dropped rows."
        )

    empty_beams = sum(1 for beam in predictions if not beam)
    if empty_beams:
        raise EmptyDecodeError(
            f"{empty_beams} of {len(predictions)} products decoded to an empty beam. A beam with "
            "no candidates cannot be ranked, so top-k over it is not defined."
        )

    blank = sum(1 for beam in predictions if not any(candidate.strip() for candidate in beam))
    if blank == len(predictions):
        raise EmptyDecodeError(
            f"every one of {len(predictions)} beams contains only blank strings. The decoder "
            "emitted nothing; an invalid_rate computed from this would be meaningless."
        )

    overlong = [len(beam) for beam in predictions if len(beam) > width]
    if overlong:
        raise EmptyDecodeError(
            f"{len(overlong)} beams are wider than the requested width {width} "
            f"(largest {max(overlong)}); the ranks top-k is read from are not what was asked for."
        )


def canonical_reactants(smiles: str) -> str | None:
    """Canonicalise a reactant set so comparison is molecular, not textual.

    Fragments are canonicalised individually and then SORTED: `A.B` and `B.A` are the same answer,
    and counting one of them wrong would understate top-k by however often the decoder happened to
    emit the components in the other order.
    """
    parts = [part for part in smiles.split(".") if part]
    if not parts:
        return None

    canonical: list[str] = []
    for part in parts:
        molecule = Chem.MolFromSmiles(part)
        if molecule is None or molecule.GetNumAtoms() == 0:
            return None
        canonical.append(str(Chem.MolToSmiles(molecule)))
    return ".".join(sorted(canonical))


def top_k_accuracy(
    predictions: list[list[str]],
    targets: list[str],
    *,
    ks: tuple[int, ...] = TOP_K,
) -> RetroMetrics:
    """Exact match of canonicalised reactants within the first k candidates.

    An invalid candidate occupies its rank rather than being skipped: at inference the beam is
    what a user is shown, so dropping the unparseable ones and sliding the rest up would report a
    top-5 the deployed system cannot deliver.
    """
    if len(predictions) != len(targets):
        raise ValueError(f"{len(predictions)} prediction lists for {len(targets)} targets")

    RDLogger.DisableLog("rdApp.*")
    hits = dict.fromkeys(ks, 0)
    invalid = 0
    total_candidates = 0

    try:
        for beam, target in zip(predictions, targets, strict=True):
            reference = canonical_reactants(target)
            canonical_beam = [canonical_reactants(candidate) for candidate in beam]
            total_candidates += len(beam)
            invalid += sum(1 for candidate in canonical_beam if candidate is None)

            for k in ks:
                if reference is not None and reference in canonical_beam[:k]:
                    hits[k] += 1
    finally:
        RDLogger.EnableLog("rdApp.*")

    examples = len(targets)
    return RetroMetrics(
        top_k={k: hits[k] / examples if examples else 0.0 for k in ks},
        invalid_rate=invalid / total_candidates if total_candidates else 0.0,
        n_examples=examples,
        n_candidates=total_candidates,
    )


def summarise(metrics: RetroMetrics) -> dict[str, object]:
    return asdict(metrics)


__all__ = ["TOP_K", "RetroMetrics", "canonical_reactants", "summarise", "top_k_accuracy"]
