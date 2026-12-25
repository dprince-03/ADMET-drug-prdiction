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

    def as_dict(self) -> dict[str, float | int]:
        flat: dict[str, float | int] = {
            f"top_{k}": value for k, value in sorted(self.top_k.items())
        }
        flat["invalid_rate"] = self.invalid_rate
        flat["n_examples"] = self.n_examples
        return flat

    def __str__(self) -> str:
        parts = [f"top-{k} {value:.4f}" for k, value in sorted(self.top_k.items())]
        return f"{' | '.join(parts)} | invalid {self.invalid_rate:.4f} (n={self.n_examples})"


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
        raise ValueError(
            f"{len(predictions)} prediction lists for {len(targets)} targets"
        )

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
