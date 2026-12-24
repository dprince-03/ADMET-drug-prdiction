# 10 — Serving

Phase 6, optional for the science, not for the portfolio. Three processes, two languages, two
deployment targets. The reasoning is [ADR-0009](adr/0009-node-backend-python-inference.md).

---

## 1. Shape

```
   browser
      │  HTTPS
      ▼
   frontend/              Next.js, plain JavaScript — hosted separately (Vercel / Render static)
      │  HTTPS, cross-origin, base URL from env
      ▼
   backend/               Node 22 + Express, plain JavaScript
      │   ├── Redis        cache: canonical SMILES + model version
      │   ├── PostgreSQL   molecules, predictions, jobs, model versions
      │   └── worker       batch jobs, same codebase
      │  HTTP, internal network only
      ▼
   ml/server/              Python + FastAPI. SMILES in, full profile out. Stateless.
      │
      ▼
   ml/artifacts/releases/<version>/    fetched at startup from object storage
```

The inference service is never exposed publicly. The frontend never calls it.

## 2. Stack

| Layer | Choice |
|---|---|
| Frontend | Next.js (App Router), JavaScript, no TypeScript |
| Molecule drawing | RDKit.js (WASM) in the browser |
| Backend | Node 22, Express 5, ESM |
| Validation | `ajv` against `backend/openapi.yaml`, requests and responses |
| Database | PostgreSQL 16, `pg` with plain SQL — no ORM |
| Migrations | `node-pg-migrate` |
| Cache / queue | Redis (`ioredis`) |
| Inference | Python 3.11, FastAPI, Uvicorn, PyTorch CPU |
| Proxy | Nginx |
| Local orchestration | Docker Compose |

## 3. Backend endpoints

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/predict` | One molecule, full profile |
| `POST` | `/v1/predict/batch` | Up to 10,000 SMILES; returns a job id |
| `GET` | `/v1/jobs/{id}` | Job status and results |
| `GET` | `/v1/models` | Available versions and their model cards |
| `GET` | `/healthz` | Liveness |
| `GET` | `/readyz` | Database reachable **and** inference service responding |

### Request

```json
{ "smiles": "CC(=O)OC1=CC=CC=C1C(=O)O" }
```

### Response

```json
{
  "input_smiles": "CC(=O)OC1=CC=CC=C1C(=O)O",
  "canonical_smiles": "CC(=O)Oc1ccccc1C(=O)O",
  "inchikey": "BSYNRYMUTXBXSQ-UHFFFAOYSA-N",
  "model_version": "v1.0.0",
  "admet": {
    "Caco2_Wang": {
      "value": -4.52, "task": "regression", "units": "log cm/s", "test_mae": 0.33,
      "applicability": { "max_tanimoto_to_train": 0.62, "band": "in", "threshold": 0.31, "n_train": 728 }
    },
    "BBB_Martins": {
      "value": 0.83, "task": "classification", "test_auroc": 0.897,
      "applicability": { "max_tanimoto_to_train": 0.28, "band": "out", "threshold": 0.34, "n_train": 1580 }
    }
  },
  "feasibility": {
    "verdict": "feasible",
    "candidates": [{ "reactants": "CC(=O)OC(C)=O.Oc1ccccc1C(=O)O", "all_purchasable": true }],
    "model_top1_accuracy": 0.41
  },
  "druglikeness": { "qed": 0.55, "sascore": 1.42, "lipinski_violations": 0,
                    "mol_wt": 180.16, "logp": 1.31, "tpsa": 63.6 },
  "applicability": {
    "worst_band": "out",
    "endpoints_out_of_domain": ["BBB_Martins"],
    "method": "max Tanimoto to training set, ECFP4 r=2, 2048 bits; per-endpoint threshold at the 5th percentile of training leave-one-out nearest-neighbour similarity"
  },
  "disclaimer": "Research use only. Not clinical guidance."
}
```

Four things in that payload are non-negotiable: the **applicability band**, each endpoint's
**test metric** beside its prediction, the feasibility model's **stated accuracy**, and the
**disclaimer**. A number without its uncertainty invites misuse — see [15-SCOPE-AND-LIMITS](15-SCOPE-AND-LIMITS.md).

**Applicability is per endpoint.** `admet.<endpoint>.applicability` is the authoritative figure;
each endpoint has its own training set and therefore its own domain and its own calibrated
threshold. The top-level `applicability` block is a **roll-up for the banner only** — `worst_band`
across the 22 endpoints, the list that fell outside, and the method used. It deliberately carries
no single similarity number, because there is no single training set to measure against. The
reasoning is [ADR-0010](adr/0010-per-endpoint-applicability-domain.md).

## 4. The inference service

One endpoint, `POST /infer`. Takes `{ "smiles": "..." }`, returns the `admet`, `feasibility`,
`druglikeness` and `applicability` blocks. No database, no cache, no auth — the backend owns all
of that. Stateless, so it scales by running more copies.

Loads `releases/<MODEL_VERSION>/` at startup: 22 checkpoints, the retrosynthesis model, the
scalers and the vocabulary. One load, never per request. See
[14-MODEL-ARTIFACTS](14-MODEL-ARTIFACTS.md).

Imports `admet.models`, `admet.featurisers`, `admet.chem`, `admet.feasibility`. Not Lightning
trainers, not Optuna, not MLflow, not `admet.data`.

## 5. Contract and validation

`backend/openapi.yaml` is hand-written and is the single source of truth. Nothing is generated,
because there is no TypeScript to generate into — which makes runtime validation the only
protection against drift:

- `ajv` validates every request body on the way in.
- `ajv` validates every response body on the way out, in development and in CI. A response that
  violates its own schema fails the test suite.
- `frontend/src/lib/api.js` is hand-written against the same spec and asserts the shape of what it
  receives before rendering.

Serve the spec at `/v1/openapi.yaml` and mount Swagger UI at `/docs`.

## 6. Database schema

```sql
CREATE TABLE molecules (
    id               BIGSERIAL PRIMARY KEY,
    inchikey         TEXT NOT NULL UNIQUE,
    canonical_smiles TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE model_versions (
    id           BIGSERIAL PRIMARY KEY,
    version      TEXT NOT NULL UNIQUE,
    git_sha      TEXT NOT NULL,
    artefact_uri TEXT NOT NULL,
    model_card   JSONB NOT NULL,
    activated_at TIMESTAMPTZ,
    retired_at   TIMESTAMPTZ
);

CREATE TABLE predictions (
    id               BIGSERIAL PRIMARY KEY,
    molecule_id      BIGINT NOT NULL REFERENCES molecules(id),
    model_version_id BIGINT NOT NULL REFERENCES model_versions(id),
    admet            JSONB NOT NULL,
    feasibility      JSONB,
    druglikeness     JSONB NOT NULL,
    applicability    JSONB NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (molecule_id, model_version_id)
);

CREATE TABLE jobs (
    id          UUID PRIMARY KEY,
    status      TEXT NOT NULL CHECK (status IN ('queued','running','done','failed')),
    total       INTEGER NOT NULL,
    completed   INTEGER NOT NULL DEFAULT 0,
    error       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ
);

CREATE TABLE name_resolutions (
    id            BIGSERIAL PRIMARY KEY,
    query_norm    TEXT NOT NULL UNIQUE,   -- lowercased, whitespace-collapsed query
    query_raw     TEXT NOT NULL,
    kind          TEXT NOT NULL CHECK (kind IN ('single','combination_product','ambiguous','not_found')),
    components    JSONB NOT NULL,         -- [] when not_found
    source        TEXT NOT NULL CHECK (source IN ('opsin','pubchem')),
    resolved_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX ON predictions (molecule_id, model_version_id);
CREATE INDEX ON jobs (status, created_at);
```

- `inchikey` is the natural key. The same molecule submitted two different ways resolves to one row.
- `UNIQUE (molecule_id, model_version_id)` makes repeat submissions idempotent.
- `model_card` is stored, not referenced, so a prediction stays explainable even if the artefact
  is deleted.
- `name_resolutions` caches by `query_norm`, so PubChem is called once per distinct name. `not_found`
  is cached too — a novel compound asked for twice should not cost two round trips. Storing the raw
  query alongside the normalised one keeps the cache debuggable when a lookup surprises someone.
- The RDKit PostgreSQL cartridge would enable substructure search over stored molecules. Out of
  scope until everything else works.

## 7. Caching

```
key   pred:{model_version}:{inchikey}
value the response JSON
ttl   none — invalidated by the version changing
```

Inference is the expensive step; the cache makes the UI feel instant and lets one worker absorb a
batch upload.

## 8. Separate hosting

Frontend and backend deploy independently, which makes three things real configuration rather than
afterthoughts.

| Concern | Handling |
|---|---|
| **CORS** | The backend allows the frontend's exact origin. No wildcard, including in development — use `http://localhost:3000` explicitly. |
| **API base URL** | `NEXT_PUBLIC_API_URL`, read at build time. Separate values per environment. |
| **No Next.js proxying** | No `rewrites` tunnelling `/api/*` to the backend. It hides CORS problems in development that then appear in production, and it routes every call through the frontend host for nothing. |
| **Preflight cost** | Keep requests simple where possible; cache preflight with `Access-Control-Max-Age`. |
| **Independent deploys** | A frontend deploy must work against the currently deployed backend. Additive API changes only, or version the route. |

Targets: frontend on Vercel or Render static; backend, worker and inference on a single small VM
or Render services behind Nginx; Postgres and Redis managed. `infra/scripts/` holds
`deploy-backend.sh` and `deploy-frontend.sh` separately — they are never one script.

## 9. Local development

```bash
make up    # backend, worker, ml-server, postgres, redis
cd frontend && npm run dev
```

The frontend is deliberately not in Compose. It runs on the host against
`NEXT_PUBLIC_API_URL=http://localhost:8080`, which exercises the same cross-origin path as
production.

## 10. Non-functional

| ID | Requirement |
|---|---|
| S-1 | Single-molecule ADMET profile under 500 ms on CPU, excluding model load and feasibility ([02-SRS](02-SRS.md) NFR-7) |
| S-2 | Models loaded once at inference-service startup, never per request |
| S-3 | Batch jobs processed by the worker, never in the request path |
| S-4 | Rate limited at Nginx and again in Express |
| S-5 | Structured JSON logs with a request id propagated to the inference service |
| S-6 | `docker compose up` starts backend, worker, inference, Postgres and Redis |
| S-7 | Input SMILES validated with RDKit.js before the backend calls inference; invalid input returns 422 without a round trip |
| S-8 | If the inference service is unreachable, prediction routes return 503 while cached results and job status keep working |
| S-9 | The backend's dependency tree contains no Python and no model runtime, asserted by test |
