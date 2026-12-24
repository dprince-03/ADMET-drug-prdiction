# ADR-0008 — One monorepo, split by audience, with the model as its own top-level directory

**Status:** Accepted, partly superseded by [ADR-0009](0009-node-backend-python-inference.md) · **Date:** 2026-12-23

> **Amendment, 2026-12-24.** The backend is Node + Express in plain JavaScript, not Python, and the
> frontend is hosted separately. The final layout is six top-level directories — `ml/`, `backend/`,
> `frontend/`, `infra/`, `data/`, `docs/` — not `apps/` and `packages/`. The reasoning below for
> giving the model its own top-level directory, and for the no-import boundary, stands unchanged;
> the naming and the contract mechanics are superseded by ADR-0009 and
> [08-REPO-STRUCTURE](../08-REPO-STRUCTURE.md).

## Context

The documentation originally described a single research repository with `serving/` as a
subdirectory. Once phase 6 exists there is a FastAPI service, a PostgreSQL database, a Redis cache,
a batch worker, a web UI and deployment configuration — none of which belongs inside a package
whose job is training models.

The proposal raised: top-level `frontend/` (or `clients/`), `backend/`, `models/` for the AI,
`infra/` for hosting, `docs/` for documentation.

## Decision

Adopt that shape, with four adjustments:

- `models/` becomes **`ml/`**
- `frontend/` becomes **`apps/web/`**
- `backend/` becomes **`apps/api/`** and **`apps/worker/`**
- add **`packages/contracts/`**

One repository, not several. The move from the research layout to this one happens when phase 6
starts, not before.

## Rationale

**Why the model gets its own top-level directory.** Training is a different discipline with a
different dependency tree, a different cadence and a different definition of done. Nested under a
backend it would inherit the API's dependencies and release cycle, which is wrong in both
directions — a model retrain should not redeploy the API, and an API hotfix should not touch the
training environment.

**Why `ml/` and not `models/`.** In a repository that also contains a backend, `models/` has two
prior meanings a reader will reach for first: ORM models and saved weight files. The API will have
`apps/api/src/api/db/models.py`, so a top-level `models/` meaning "the neural networks" creates a
genuine ambiguity in conversation and in import paths.

**Why `apps/` and `packages/`.** It leaves room for a second client without restructuring, and it
is the convention already familiar from JavaScript monorepos.

**Why `packages/contracts/` was added.** It was the gap in the proposal and the one that causes the
most pain in practice. With a hand-written OpenAPI spec as the single source of truth and both the
Pydantic schemas and the TypeScript client generated from it, frontend and backend cannot drift.
Without it, drift is discovered in the browser.

**Why one repository rather than three.** A single developer, one deployable product, and changes
that frequently cross boundaries — adding a field to the prediction response touches the contract,
the API and the web client in one commit. Separate repositories would turn that into three pull
requests and a version-coordination problem, in exchange for independent release cycles that nobody
needs at this scale. Splitting later is straightforward; `ml/` in particular has no inbound
dependencies, so it can be lifted out whole if it ever needs to be.

**The boundary that earns the structure.** `apps/api/` loads a TorchScript artefact and a JSON model
card from `ml/artifacts/`. It must never import `ml/src/admet/`. That rule keeps the serving image
free of PyTorch Geometric, XGBoost, Optuna and MLflow, and it is enforced by a test, not by good
intentions. RDKit is the single exception: the API imports it directly for canonicalisation and
drug-likeness, not via the training package.

## Consequences

- Two toolchains in one repository. `uv` for three Python projects, `pnpm` for one TypeScript
  project, and no task runner that spans both — a root `Makefile` delegates. Unfashionable and
  adequate.
- CI needs path filters, so a web change does not run the ML suite.
- The model handoff becomes an explicit artefact with a version and a model card, which is better
  practice than importing a checkpoint path, and makes "which model produced this prediction"
  answerable.
- `ml/results/` stays committed; `ml/artifacts/` holds exported models and is gitignored except for
  the model cards.
- Phases 1–5 run in the research layout. The migration is a `git mv` plus a `Makefile`, done once,
  at the start of phase 6.

## Alternatives rejected

- **Three separate repositories** — real release independence, but cross-cutting changes become
  multi-repo choreography for a solo developer.
- **Keep `serving/` nested in the research repo** — fine for a demo, wrong once there is a database,
  a worker and a web client.
- **`backend/` as one directory containing the worker** — merging later is easy, unpicking is not.
- **Generating the OpenAPI spec from FastAPI instead of hand-writing it** — convenient, but then the
  contract follows the implementation rather than constraining it, and the frontend has no stable
  thing to build against before the endpoint exists.
