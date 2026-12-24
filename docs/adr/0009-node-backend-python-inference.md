# ADR-0009 — Node + Express backend, with a Python inference service behind it

**Status:** Accepted · **Date:** 2026-12-24 · **Supersedes part of** [ADR-0008](0008-monorepo-shape.md)

## Context

Earlier documentation assumed a Python backend (FastAPI) because the model is in Python. That was
an assumption, not a requirement. The backend is Node 22 with Express, in plain JavaScript — no
TypeScript. The frontend is Next.js, also plain JavaScript, and is hosted separately from the
backend.

That raises a question the Python assumption had hidden: how does a Node process run a PyTorch
Geometric model?

## Decision

It does not. Three processes:

| Process | Language | Responsibility |
|---|---|---|
| `backend/` | Node + Express | The API. Auth, validation, persistence, caching, batch jobs, rate limiting. Owns Postgres and Redis. |
| `ml/server/` | Python + FastAPI | One endpoint: SMILES in, full profile out. Loads checkpoints at startup. Stateless. No database. |
| `frontend/` | Next.js | Browser client. Talks only to `backend/`. Deployed separately. |

Node calls `POST http://ml-server:8000/infer` over the internal network. The inference service is
never exposed publicly.

## Rationale

**Why not run the model in Node.** The route would be exporting to ONNX and using
`onnxruntime-node`. For most networks that works. For a message-passing GNN it is a known
difficulty: the scatter operations at the core of message passing have long-standing gaps in ONNX
support — `scatter_reduce` export fails for common configurations, and `torch_scatter` operators
are unrecognised by both stock PyTorch export and ONNX. Groups needing GNN inference outside
Python hit this repeatedly, and the workarounds involve rewriting message passing in exportable
primitives and then re-verifying numerical equivalence against the PyTorch model. That is a
research task wearing an engineering disguise, and it would sit on the critical path of a phase
whose actual purpose is a demo.

A second reason stands independently: RDKit. The profile needs canonicalisation, descriptors, QED
and SAscore. RDKit.js exists and is official, but it is a deliberate subset of RDKit compiled to
WebAssembly, and its bundle is around 30 MB. Keeping the authoritative chemistry in Python, where
full RDKit lives, removes a whole class of "the number differs between the browser and the model"
bugs.

**Why this is the better boundary anyway.** It would be the right design even in an
all-Python stack. The API's concerns — auth, persistence, queueing, rate limiting — change on a
different cadence from the model, and a model redeploy should not restart the API. Separating them
makes the inference service independently scalable, independently restartable, and trivially
replaceable if the model is ever rewritten.

**Why plain JavaScript changes the contract story.** With no TypeScript there is no compile-time
check that the frontend and backend agree. `backend/openapi.yaml` stays hand-written and becomes
*more* load-bearing: `ajv` validates both requests and responses against it at runtime, and a
response that violates its own schema fails in CI. The frontend's `src/lib/api.js` is hand-written
against the same spec and asserts shapes before rendering. In a TypeScript repo the compiler
catches drift; here, runtime validation is the only thing that does.

**Where RDKit.js still earns its place:** in the browser, drawing the molecule from a SMILES
string. That is a rendering concern, it avoids a round trip, and nothing depends on its numbers.

## Consequences

- Three services in Compose instead of two: `backend`, `worker`, `ml-server`, plus Postgres and Redis.
- An internal network hop per uncached prediction. Immaterial — inference dominates, and Redis
  absorbs repeats.
- The inference service must be health-checked and must fail closed: if it is down, the API returns
  503 for prediction routes while continuing to serve cached results and job status.
- `ml/server/` may import `admet.models`, `admet.featurisers`, `admet.chem` and
  `admet.feasibility`, but not Lightning trainers, Optuna, MLflow or `admet.data`. Its image
  installs the inference extra only.
- The backend never installs Python and never holds a checkpoint. Enforced by
  `backend/tests/no-python.test.js`.
- Separate hosting means CORS is real configuration, not an afterthought: the backend allows the
  frontend's origin explicitly, and the frontend reads its API base URL from an environment
  variable at build time.
- No TypeScript anywhere, including no generated clients.

## Alternatives rejected

- **ONNX + `onnxruntime-node`** — attractive on paper; the GNN export problem makes it a research
  risk on a demo's critical path. Revisit only if the final model turns out to be the XGBoost
  baseline, which exports cleanly.
- **Python backend (FastAPI) for everything** — fewer processes, but it is not the stack asked for,
  and it couples the API's release cycle to the model's.
- **Node backend shelling out to a Python script per request** — no warm model, process start per
  call, no concurrency story. Strictly worse than an HTTP service.
- **TorchServe or BentoML instead of a hand-written FastAPI service** — more machinery than one
  endpoint justifies.
