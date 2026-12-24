# 08 — Repository structure

Two layouts. **Layout A** is the research-only repository, correct while the project is just the
model. **Layout B** is the product monorepo, adopted when phase 6 starts. The reasoning is in
[ADR-0008](adr/0008-monorepo-shape.md); the Node/Python boundary is [ADR-0009](adr/0009-node-backend-python-inference.md).

> **Amendment, 2026-12-24.** The repository was scaffolded directly in **Layout B**, so the phase-6
> migration described below has already happened and will not be performed again. Phases 1–5 run
> inside `ml/` with the other five directories present but empty. Layout A is kept as the record of
> the alternative and of what a research-only checkout looks like; paths in the other documents are
> Layout B paths. The inference service directory is `ml/server/`, not `ml/serve/`.

---

## Layout A — research only (phases 1–5)

```text
admet-dl/
├─ CLAUDE.md
├─ README.md
├─ pyproject.toml
├─ Makefile
├─ configs/                      # Hydra
├─ data/                         # gitignored
├─ src/admet/                    # the package
├─ scripts/
├─ notebooks/
├─ tests/
├─ results/
└─ docs/
```

One toolchain, one lockfile. Correct until there is an API to build.

---

## Layout B — product monorepo (from phase 6)

Six top-level directories. Python only inside `ml/`; JavaScript everywhere else; no TypeScript.

```text
admet-platform/
├─ CLAUDE.md
├─ README.md
├─ Makefile                      # one entrypoint across both toolchains
├─ .github/workflows/            # path-filtered CI, one job per directory
│
├─ ml/                           # Python. Training, evaluation, and the inference service.
│  ├─ pyproject.toml
│  ├─ configs/                   # Hydra
│  ├─ src/admet/
│  │  ├─ data/                   # download, clean, splits, datamodule
│  │  ├─ featurisers/            # graph, tokens, fingerprint
│  │  ├─ models/                 # gnn, sequence, cnn, fusion, heads, lit_module
│  │  ├─ baselines/              # xgb
│  │  ├─ eval/                   # metrics, ablation, gates, applicability
│  │  ├─ chem/                   # druglikeness — computed, never predicted
│  │  ├─ feasibility/            # ← the retrosynthesis subsystem, see docs/13
│  │  │  ├─ data.py              #   USPTO-50k ingestion, reaction parsing
│  │  │  ├─ tokeniser.py         #   shared regex, reaction-aware
│  │  │  ├─ vocab.py
│  │  │  ├─ encoder.py           #   3-layer BiLSTM
│  │  │  ├─ decoder.py           #   3-layer LSTM + Luong attention
│  │  │  ├─ seq2seq.py           #   the assembled model
│  │  │  ├─ beam.py              #   beam search decoding
│  │  │  ├─ building_blocks.py   #   purchasable-block matching
│  │  │  ├─ scoring.py           #   top-k -> feasibility verdict
│  │  │  ├─ eval.py              #   top-k accuracy, invalid rate, coverage
│  │  │  └─ lit_module.py
│  │  ├─ export.py               # checkpoint -> artifacts/ + model card
│  │  └─ cli.py
│  ├─ server/                    # ← the inference service. FastAPI, one job.
│  │  ├─ app.py                  #   POST /infer: SMILES in, full profile out
│  │  ├─ loader.py               #   loads checkpoints + model cards at startup
│  │  └─ tests/
│  ├─ scripts/
│  ├─ notebooks/
│  ├─ tests/
│  ├─ results/                   # committed
│  └─ artifacts/                 # checkpoints + model cards; cards committed
│
├─ backend/                      # Node 22 + Express. JavaScript, ESM. No Python, no model.
│  ├─ package.json
│  ├─ openapi.yaml               # hand-written; the contract
│  ├─ src/
│  │  ├─ server.js               #   listen, signals, graceful shutdown
│  │  ├─ app.js                  #   the Express app: middleware + route mounting
│  │  ├─ routes/                 #   paths and method wiring only
│  │  │  ├─ predict.js
│  │  │  ├─ jobs.js
│  │  │  ├─ models.js
│  │  │  └─ health.js
│  │  ├─ controllers/            #   request -> service call -> response shape
│  │  │  ├─ predict.js
│  │  │  ├─ jobs.js
│  │  │  └─ models.js
│  │  ├─ services/
│  │  │  ├─ inference.js         #   HTTP client for ml/server
│  │  │  ├─ cache.js             #   Redis
│  │  │  └─ jobs.js              #   batch queue
│  │  ├─ db/
│  │  │  ├─ pool.js              #   pg
│  │  │  ├─ queries/             #   plain SQL, no ORM
│  │  │  └─ migrations/          #   node-pg-migrate
│  │  ├─ middleware/
│  │  │  ├─ validate.js          #   ajv against openapi.yaml
│  │  │  ├─ error.js
│  │  │  └─ ratelimit.js
│  │  ├─ lib/chem.js             #   RDKit.js (wasm) for SMILES validation
│  │  └─ config.js               #   env parsing; no value read from process.env elsewhere
│  ├─ worker/                    #   the batch worker
│  │  └─ index.js                #   batch job processor
│  └─ tests/
│
├─ frontend/                     # Next.js. JavaScript, no TypeScript. Deployed separately.
│  ├─ package.json
│  ├─ next.config.mjs
│  ├─ jsconfig.json
│  ├─ src/
│  │  ├─ app/
│  │  │  ├─ page.js              #   single-molecule prediction
│  │  │  ├─ batch/page.js
│  │  │  └─ layout.js
│  │  ├─ components/
│  │  │  ├─ MoleculeViewer.js    #   RDKit.js in the browser, draws the structure
│  │  │  ├─ AdmetTable.js
│  │  │  ├─ FeasibilityCard.js
│  │  │  └─ DomainWarning.js
│  │  └─ lib/
│  │     └─ api.js               #   hand-written client; base URL from env
│  └─ tests/
│
├─ infra/
│  ├─ docker/
│  │  ├─ ml-server.Dockerfile
│  │  ├─ ml-train.Dockerfile
│  │  ├─ backend.Dockerfile
│  │  └─ worker.Dockerfile
│  ├─ compose/
│  │  ├─ docker-compose.yml      #   local: backend, worker, ml-server, postgres, redis
│  │  └─ docker-compose.prod.yml
│  ├─ nginx/
│  └─ scripts/                   #   deploy-backend.sh, deploy-frontend.sh, backup.sh
│
├─ data/                         # gitignored; written by ml/
│  ├─ raw/  processed/  featurised/  uspto/
│  └─ logs/drops.csv
│
└─ docs/                         # this set, plus adr/
```

Frontend is **not** in the Compose file. It deploys on its own — see
[10-SERVING](10-SERVING.md) §8.

---

## The three boundaries

### 1. `backend/` never loads a model

```
  ml/artifacts/  ──loaded by──►  ml/server/  ◄──HTTP──  backend/  ◄──HTTP──  frontend/
   checkpoints                   FastAPI               Express              Next.js
   model cards                   Python                JavaScript           JavaScript
                                 one job               everything else      browser
```

Node calls `POST http://ml-server:8000/infer` with a SMILES string and receives the full profile.
It never loads PyTorch, never sees a checkpoint, never knows a GNN exists.

This is not a compromise forced by Node — it is the better boundary. Exporting a PyTorch Geometric
model to ONNX so that Node could run it directly is a long-standing difficulty: the scatter
operations at the heart of message passing have persistent gaps in ONNX support, with
`scatter_reduce` export failing for common configurations and `torch_scatter` operators
unrecognised by both stock PyTorch export and ONNX. Teams who need GNN inference outside Python
routinely hit this. Keeping inference in Python sidesteps the problem permanently.

### 2. `ml/server/` imports model definitions, not training code

It may import `admet.models`, `admet.featurisers`, `admet.chem` and `admet.feasibility`. It must
not import Lightning trainers, Optuna, MLflow or anything under `admet.data`. Its container
installs the inference extra, not the full training tree.

### 3. `backend/openapi.yaml` is the contract

Hand-written, and the single source of truth for the HTTP surface. Because there is no TypeScript,
nothing is generated and nothing is type-checked at build time — so validation has to happen at
runtime, on both ends of every request:

- **Backend:** `ajv` validates request bodies and response payloads against the spec. A response
  that does not match its own schema fails in CI, not in the browser.
- **Frontend:** `src/lib/api.js` is hand-written against the same spec, and asserts the shape of
  what comes back before rendering it.

In a TypeScript repo the compiler catches drift. Here, nothing does unless the schema is enforced
at runtime, which makes `openapi.yaml` more important than it would otherwise be, not less.

---

## Why these names

| Proposed      | Kept? | Note                                           |
| ------------- | ----- | ---------------------------------------------- |
| `ml/`       | Yes   | Python lives here and nowhere else             |
| `backend/`  | Yes   | Node + Express, plain JavaScript               |
| `frontend/` | Yes   | Next.js, plain JavaScript, deployed separately |
| `infra/`    | Yes   | —                                             |
| `data/`     | Yes   | Gitignored; `ml/` is the only writer         |
| `docs/`     | Yes   | —                                             |

Six directories, as proposed. The inference service lives at `ml/server/` rather than becoming a
seventh: it is Python, it loads the model, and it belongs with the model.

---

## Toolchains

Two of them, and nothing spans both. A root `Makefile` delegates:

```make
setup:
	cd ml && uv sync
	cd backend && npm ci
	cd frontend && npm ci

lint:
	cd ml && ruff check . && mypy src/
	cd backend && npx eslint .
	cd frontend && npx eslint .

test:
	cd ml && pytest
	cd backend && npm test
	cd frontend && npm test

up:
	docker compose -f infra/compose/docker-compose.yml up --build

train:
	cd ml && admet train model $(ARGS)

export:
	cd ml && admet export --version $(VERSION)
```

CI path filters: a change under `frontend/` runs the frontend job only.

---

## Module boundaries

| Rule                                                                  | Reason                                                                |
| --------------------------------------------------------------------- | --------------------------------------------------------------------- |
| `backend/` has no Python dependency and loads no model              | Keeps the Node image small and the backend deployable on its own      |
| `ml/server/` imports model code, never training code                 | Inference container stays lean; training deps never ship              |
| `ml/` imports nothing else in the repo                              | Research stays runnable alone, anywhere                               |
| `frontend/` reaches the backend only through `src/lib/api.js`     | One place to change the base URL, one place to assert response shapes |
| `frontend/` never calls `ml/server` directly                       | The backend owns auth, caching, persistence and rate limiting         |
| `backend/openapi.yaml` is hand-written; validation is runtime       | No compiler to catch drift in plain JavaScript                        |
| A route declares a path; a controller shapes a request; a service holds the logic | Keeps HTTP concerns out of the logic, so the batch worker can call the same service without Express |
| Nothing imports from `ml/notebooks/`                                | Notebooks explore; `src/` is trained and tested                     |
| `infra/` contains no application logic                              | If it has business rules, it is an app                                |
| `admet.chem.druglikeness` is never imported by label-producing code | Structural enforcement of the no-computed-labels rule                 |

---

## Naming conventions

| Thing             | Convention                             | Example                                             |
| ----------------- | -------------------------------------- | --------------------------------------------------- |
| Python modules    | `snake_case`                         | `fingerprint.py`                                  |
| Python classes    | `PascalCase`                         | `GINEEncoder`, `RetroSeq2Seq`                   |
| JS modules        | `camelCase.js`                       | `inference.js`, `rateLimit.js`                  |
| React components  | `PascalCase.js`                      | `MoleculeViewer.js`                               |
| SQL migrations    | `NNN_description.sql`                | `003_add_feasibility_column.sql`                  |
| Config files      | `snake_case.yaml`                    | `gnn_only.yaml`                                   |
| Dataset keys      | TDC's identifier, verbatim             | `Caco2_Wang`                                      |
| Result files      | `ml/results/<stage>.parquet`         | `ml/results/ablation.parquet`                     |
| Checkpoints       | `<dataset>__<config>__seed<N>.ckpt`  | `BBB_Martins__fusion_all__seed3.ckpt`             |
| Artefact versions | `ml/artifacts/v<MAJOR.MINOR.PATCH>/` | `ml/artifacts/v1.2.0/`                            |
| Branches          | `<type>/<scope>-<desc>`              | `feat/ml-gated-fusion`, `fix/backend-cache-key` |

---

## Three rules that keep this from rotting

1. **Nothing imports from `notebooks/`.**
2. **Every ML run is a config, not an edited file.** 550 runs for the grid.
3. **Seeds are set and recorded.** Five per benchmark, mean and standard deviation reported.

## The tests that matter

- `ml/tests/test_splits.py` — scaffold leaking between train and test
- `ml/tests/test_no_scaler_leak.py` — the most common silent leak
- `ml/tests/test_no_computed_labels.py` — the failure that sank the previous version
- `ml/tests/test_feasibility_not_sascore.py` — the same failure, feasibility edition
- `backend/tests/contract.test.js` — every response validates against `openapi.yaml`
- `backend/tests/no-python.test.js` — asserts the Node dependency tree contains no model runtime
