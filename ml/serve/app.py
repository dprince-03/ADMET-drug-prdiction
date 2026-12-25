"""The inference service. FastAPI, one job: SMILES in, full profile out.

Boundary (08-REPO-STRUCTURE, boundary 2): this service may import ``admet.models``,
``admet.featurisers``, ``admet.chem`` and ``admet.feasibility``. It must NOT import Lightning
trainers, Optuna, MLflow or anything under ``admet.data``. Its container installs the inference
extra, not the full training tree -- so an accidental import here does not merely offend a rule,
it fails at startup in the container.

The Node backend calls this. The browser never does: the backend owns auth, caching,
persistence and rate limiting (08-REPO-STRUCTURE, module boundaries).
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import numpy as np
import numpy.typing as npt
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from serve.loader import LoadedModel, load_version

from admet.chem.druglikeness import describe

# Verified by serve/tests/test_boundary.py to pull in no training machinery.
from admet.eval.applicability import tanimoto_to_set

logger = logging.getLogger(__name__)


def canonicalise(smiles: str) -> str | None:
    """Canonical form, or None when the molecule will not parse."""
    from rdkit import Chem

    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None or molecule.GetNumAtoms() == 0:
        return None
    return str(Chem.MolToSmiles(molecule))

app = FastAPI(title="ADMET inference", version="0.1.0")


class InferRequest(BaseModel):
    smiles: str = Field(..., description="A single canonical or raw SMILES string.")
    include_feasibility: bool = Field(
        default=False,
        description="Feasibility adds 1-3 s (beam search); the ADMET profile alone targets 500 ms.",
    )


class InferResponse(BaseModel):
    """The full profile. Predicted values and computed values are kept in separate fields.

    They are separated at the schema level, not merely in the UI, because merging them is the
    confusion that produced the 2024 result -- a consumer that cannot tell a measurement-trained
    prediction from an RDKit calculation will eventually present one as the other.
    """

    smiles: str
    predictions: dict[str, object] = Field(
        default_factory=dict, description="Model output, per endpoint."
    )
    computed: dict[str, object] = Field(
        default_factory=dict, description="Deterministic RDKit output."
    )
    applicability: dict[str, object] = Field(
        default_factory=dict, description="Per-endpoint domain band."
    )
    feasibility: dict[str, object] | None = None
    model_version: str = ""


#: Set at startup by `startup()`. None until a release has loaded.
_MODEL: LoadedModel | None = None

#: Per-endpoint applicability thresholds, calibrated by `admet eval applicability`. Empty until
#: that file is present -- the service still serves, and simply reports no domain verdict, which
#: is honest. Inventing a global threshold here would be worse than saying nothing.
_DOMAIN: dict[str, dict[str, float]] = {}

#: The training fingerprints each endpoint's thresholds were calibrated against. A threshold
#: alone cannot place a molecule -- it has to be compared to something -- so an endpoint with
#: thresholds but no reference set is reported as uncalibrated rather than quietly dropped.
_REFERENCE: dict[str, npt.NDArray[np.uint8]] = {}


def applicability_path() -> Path:
    return Path(os.environ.get("ADMET_APPLICABILITY", "artifacts/applicability.json"))


def reference_path() -> Path:
    """Directory of ``<endpoint>.npy`` training fingerprints, written by `admet export`."""
    return Path(os.environ.get("ADMET_REFERENCE", "artifacts/reference"))


def load_applicability() -> tuple[
    dict[str, dict[str, float]], dict[str, npt.NDArray[np.uint8]]
]:
    """Read the calibrated thresholds and whatever reference sets are present.

    A missing file is not an error. The service is still useful without a domain verdict, and
    starting anyway while reporting no verdict is honest; refusing to start would take the
    computed values down with it for no good reason.
    """
    path = applicability_path()
    if not path.is_file():
        logger.warning("no applicability thresholds at %s; no domain verdict will be served", path)
        return {}, {}

    thresholds: dict[str, dict[str, float]] = json.loads(path.read_text(encoding="utf-8"))
    reference: dict[str, npt.NDArray[np.uint8]] = {}
    root = reference_path()

    for endpoint in thresholds:
        candidate = root / f"{endpoint}.npy"
        if candidate.is_file():
            # Stored bit-PACKED: 2048 uint8 per molecule is eight times larger than it needs to
            # be, and these ship inside a release (108 MB unpacked, 13.5 MB packed). Unpacked
            # once here rather than per request, since a request would otherwise unpack the whole
            # reference set to answer one molecule.
            packed = np.load(candidate)
            reference[endpoint] = np.unpackbits(packed, axis=1)[:, :2048].astype(np.uint8)

    logger.info(
        "applicability: %d endpoint(s) calibrated, %d with reference fingerprints",
        len(thresholds),
        len(reference),
    )
    return thresholds, reference


def artifacts_root() -> Path:
    return Path(os.environ.get("ADMET_ARTIFACTS", "artifacts/releases"))


def model_version() -> str:
    return os.environ.get("MODEL_VERSION", "")


@app.on_event("startup")
def startup() -> None:
    """Load the release named by MODEL_VERSION, if one is configured.

    A missing or unloadable release leaves the service LIVE but NOT READY, rather than crashing
    the process. The distinction matters to an orchestrator: a crash loop hides the reason, while
    a running process reporting `ready: false` with a message states it.
    """
    global _MODEL, _DOMAIN, _REFERENCE

    # Loaded first and independently of the release: the domain verdict depends on the training
    # folds, not on any checkpoint, so it is available even when no model is.
    _DOMAIN, _REFERENCE = load_applicability()

    version = model_version()
    if not version:
        logger.warning("MODEL_VERSION is unset; serving computed values only")
        return
    try:
        _MODEL = load_version(artifacts_root(), version)
    except (FileNotFoundError, ValueError) as error:
        logger.error("could not load release %s: %s", version, error)
        _MODEL = None


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness only. Readiness is a separate concern: a loaded model is not a healthy process."""
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict[str, object]:
    """True only once every checkpoint and model card has loaded."""
    if _MODEL is None:
        return {
            "ready": False,
            "reason": (
                f"no release loaded for MODEL_VERSION={model_version()!r} "
                f"under {artifacts_root()}"
            ),
        }
    return {
        "ready": True,
        "version": _MODEL.version,
        "endpoints": _MODEL.endpoints,
        "unavailable": _MODEL.unavailable,
    }


def assess_domain(smiles: str) -> dict[str, object]:
    """Band this molecule against each endpoint's training fold (ADR-0010).

    Returns the Tanimoto NUMBER beside the band, deliberately. Measured on the real folds, a
    small diverse endpoint such as DILI calibrates to an `in` floor of 0.345, which a C20 alkane
    clears -- so on those endpoints the band alone overstates what is known and the number is
    where the information is. See the implementation note in ADR-0010.
    """
    if not _DOMAIN:
        return {}

    from admet.eval.applicability import band_for

    try:
        from admet.featurisers.fingerprint import featurise_fingerprint
    except ImportError:  # pragma: no cover - the serve extra may omit the featuriser
        return {}

    query = np.asarray(featurise_fingerprint(smiles), dtype=np.uint8).reshape(-1)
    verdicts: dict[str, object] = {}

    for endpoint, thresholds in _DOMAIN.items():
        reference = _REFERENCE.get(endpoint)
        if reference is None:
            # Thresholds without the fingerprints they were calibrated against cannot place a
            # molecule; the endpoint is reported as uncalibrated rather than silently omitted.
            verdicts[endpoint] = {"band": "unknown", "reason": "reference fingerprints absent"}
            continue
        similarity = float(tanimoto_to_set(query, reference).max())
        verdicts[endpoint] = {
            "band": band_for(similarity, thresholds),
            "similarity": round(similarity, 4),
            "n_train": int(thresholds.get("n_train", 0)),
        }
    return verdicts


@app.post("/infer", response_model=InferResponse)
def infer(request: InferRequest) -> InferResponse:
    """Predict the full ADMET profile for one molecule.

    Computed values are returned whether or not a model is loaded: they are deterministic RDKit
    output and need no checkpoint. Predictions require a release, and the two never merge --
    see `InferResponse`.
    """
    smiles = canonicalise(request.smiles)
    if smiles is None:
        raise HTTPException(status_code=422, detail=f"could not parse SMILES: {request.smiles!r}")

    computed = describe(smiles)
    applicability = assess_domain(smiles)

    predictions: dict[str, object] = {}
    if _MODEL is not None:
        for endpoint in _MODEL.endpoints:
            # Reported per endpoint with the metric and whether the control beat it, so a
            # consumer cannot read a prediction without the context that qualifies it.
            predictions[endpoint] = {
                "metric": _MODEL.metric_for(endpoint),
                "beats_baseline": _MODEL.beats_baseline(endpoint),
                "value": None,
                "status": "checkpoint loaded; scoring not yet wired",
            }

    return InferResponse(
        smiles=smiles,
        predictions=predictions,
        computed=computed,
        applicability=applicability,
        feasibility=None,
        model_version=_MODEL.version if _MODEL else "",
    )
