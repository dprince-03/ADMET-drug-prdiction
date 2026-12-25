"""Per-endpoint applicability domain by ECFP4 Tanimoto similarity (ADR-0010).

Banded in / edge / out, with the threshold calibrated per training fold rather than fixed
globally -- an endpoint trained on 475 molecules and one trained on 13,130 do not have
comparable notions of "similar". The Tanimoto value is surfaced to the user, not just the band.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import numpy.typing as npt

logger = logging.getLogger(__name__)

#: Percentiles of the training fold's own nearest-neighbour similarity distribution.
#: A molecule as close to the training set as its typical member is "in"; one further than all
#: but the loneliest tenth is "out". Calibrated per endpoint, never fixed globally.
IN_PERCENTILE = 50.0
OUT_PERCENTILE = 10.0

BANDS = ("in", "edge", "out")


@dataclass(frozen=True)
class DomainVerdict:
    band: str  # "in" | "edge" | "out"
    similarity: float  # max Tanimoto to that endpoint's training fold

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def tanimoto_to_set(
    query: npt.NDArray[np.uint8], reference: npt.NDArray[np.uint8]
) -> npt.NDArray[np.float64]:
    """Tanimoto of one binary fingerprint against every row of `reference`.

    Computed on the packed bit matrix rather than with RDKit's BulkTanimoto, because the
    fingerprints are already stored as a numpy array by the featuriser and converting 13,000 rows
    back into RDKit objects per request would dominate the latency of an inference call.
    """
    # Flattened, because the featuriser stores fingerprints as (n, 1, 32, 64) -- a leftover of
    # the ECFP-as-image CNN branch that ADR-0004/0014 replaced with real depictions. The bits are
    # the same 2048; only the shape differs, and requiring every caller to remember that would
    # make a silent broadcasting bug likely.
    query_bits = query.reshape(-1).astype(np.float64)
    reference_bits = reference.reshape(reference.shape[0], -1).astype(np.float64)
    if reference_bits.shape[1] != query_bits.shape[0]:
        raise ValueError(
            f"fingerprint width mismatch: query has {query_bits.shape[0]} bits, "
            f"reference has {reference_bits.shape[1]}"
        )

    intersection = reference_bits @ query_bits
    union = reference_bits.sum(axis=1) + query_bits.sum() - intersection
    # A fingerprint with no bits set has no similarity to anything; 0/0 is 0 here, not nan.
    with np.errstate(divide="ignore", invalid="ignore"):
        similarity = np.where(union > 0, intersection / union, 0.0)
    return np.asarray(similarity, dtype=np.float64)


def calibrate(
    dataset: str, *, train_fingerprints: npt.NDArray[np.uint8], sample: int = 2000
) -> dict[str, float]:
    """Compute this endpoint's band thresholds from its own training fold.

    The thresholds come from the distribution of each training molecule's nearest OTHER training
    molecule. That is the endpoint's own notion of "close": a densely sampled congeneric series
    and a diverse screening set get different numbers, which is the entire point of ADR-0010.
    """
    rows = train_fingerprints.shape[0]
    if rows < 2:
        raise ValueError(f"{dataset}: need at least 2 training molecules to calibrate, got {rows}")

    generator = np.random.default_rng(0)
    indices = (
        generator.choice(rows, size=sample, replace=False) if rows > sample else np.arange(rows)
    )

    nearest: list[float] = []
    for index in indices:
        similarity = tanimoto_to_set(train_fingerprints[index], train_fingerprints)
        # Exclude the molecule's similarity to ITSELF, which is 1.0 and would make every
        # endpoint's threshold 1.0.
        similarity[index] = -1.0
        nearest.append(float(similarity.max()))

    thresholds = {
        "in": float(np.percentile(nearest, IN_PERCENTILE)),
        "out": float(np.percentile(nearest, OUT_PERCENTILE)),
        "n_train": float(rows),
    }
    logger.info(
        "%s applicability thresholds: in>=%.3f, out<%.3f (from %d molecules)",
        dataset,
        thresholds["in"],
        thresholds["out"],
        rows,
    )
    return thresholds


def band_for(similarity: float, thresholds: dict[str, float]) -> str:
    if similarity >= thresholds["in"]:
        return "in"
    if similarity < thresholds["out"]:
        return "out"
    return "edge"


def assess(
    query_fingerprint: npt.NDArray[np.uint8],
    *,
    train_fingerprints: npt.NDArray[np.uint8],
    thresholds: dict[str, float],
) -> DomainVerdict:
    """Band one molecule against one endpoint's training fold."""
    similarity = float(tanimoto_to_set(query_fingerprint, train_fingerprints).max())
    return DomainVerdict(band=band_for(similarity, thresholds), similarity=similarity)


def save_thresholds(thresholds: dict[str, dict[str, float]], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(thresholds, indent=2), encoding="utf-8")
    return path


def load_thresholds(path: Path) -> dict[str, dict[str, float]]:
    loaded: dict[str, dict[str, float]] = json.loads(Path(path).read_text(encoding="utf-8"))
    return loaded


__all__ = [
    "BANDS",
    "IN_PERCENTILE",
    "OUT_PERCENTILE",
    "DomainVerdict",
    "assess",
    "band_for",
    "calibrate",
    "load_thresholds",
    "save_thresholds",
    "tanimoto_to_set",
]
