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

import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from serve.loader import LoadedModel, load_version

from admet.chem.druglikeness import describe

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
    global _MODEL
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
        applicability={},
        feasibility=None,
        model_version=_MODEL.version if _MODEL else "",
    )
