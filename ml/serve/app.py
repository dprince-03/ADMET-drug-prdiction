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

from fastapi import FastAPI
from pydantic import BaseModel, Field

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


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness only. Readiness is a separate concern: a loaded model is not a healthy process."""
    raise NotImplementedError


@app.get("/ready")
def ready() -> dict[str, object]:
    """True only once every checkpoint and model card has loaded."""
    raise NotImplementedError


@app.post("/infer", response_model=InferResponse)
def infer(request: InferRequest) -> InferResponse:
    """Predict the full ADMET profile for one molecule."""
    raise NotImplementedError
