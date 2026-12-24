# 18 — Infrastructure

Containers, deployment, secrets, backups. Two container lineages that share almost nothing, and
two deployment targets that ship independently.

---

## 1. Two lineages

| | Training image | Serving image |
|---|---|---|
| Base | `pytorch/pytorch:2.x-cuda12.x-cudnn9-runtime` | `python:3.11-slim` |
| Includes | PyG, Lightning, Optuna, MLflow, XGBoost, RDKit, full `ml/` | RDKit, PyTorch CPU, model code only |
| Size | ~8 GB | ~1.2 GB |
| Runs | On the Victus, or a rented GPU | On the server, CPU only |
| In Compose | No | Yes |
| Built | Rarely, by hand | Every release |

They are built from different Dockerfiles with no shared base, because sharing one would drag CUDA
into the serving image for nothing.

The backend and worker images are `node:22-slim` with the same source and different entrypoints.

---

## 2. Compose

```text
infra/compose/docker-compose.yml
  backend    node:22-slim        :8080    depends_on: postgres, redis, ml-server
  worker     node:22-slim        —        depends_on: postgres, redis, ml-server
  ml-server   admet-server:1.2.0   :8000    internal only
  postgres   postgres:16                  volume: pgdata
  redis      redis:7                      volume: redisdata
```

Not in Compose: the frontend, which runs on the host with `npm run dev` against
`NEXT_PUBLIC_API_URL=http://localhost:8080`. That exercises the same cross-origin path as
production instead of hiding it.

Also not in Compose: the training image. Training is not a service.

`ml-server` publishes no port to the host in production. Only `backend` can reach it.

**If the three are hosted on separate platforms rather than one VM**, that sentence no longer
holds by itself. Traffic between the backend and the inference service may cross the public
internet, and it then needs TLS plus a shared secret header — see
[16-BACKEND](16-BACKEND.md) §4. Confirm which case you are in before the first deploy; two
services in one platform account usually get a private network, two unrelated hosts do not.

---

## 3. How weights reach the serving container

Not baked into the image. The image is the code; the model is configuration.

```
  ml/artifacts/releases/v1.2.0/   ──upload──►  object storage (R2 / B2 / S3)
                                                      │
                                   MODEL_VERSION=v1.2.0
                                                      │
                                   ml-server startup: fetch, verify checksum, load
```

Consequences worth having: a new model is an environment-variable change and a restart, not a
rebuild; the same image serves any version; and rolling back is setting the variable to the
previous value.

Startup fails loudly if the release is missing its scalers or vocabulary — serving unscaled output
is worse than not serving.

---

## 4. Deployment

Two targets, two scripts, never one script.

| Component | Where | How |
|---|---|---|
| Frontend | Vercel or Render static | Git push. Build-time `NEXT_PUBLIC_API_URL`. |
| Backend + worker | One small VM, or Render services | `infra/scripts/deploy-backend.sh` |
| ml-server | Same VM (private), or its own service | `infra/scripts/deploy-inference.sh`. Needs ~1 GB RAM per worker. |
| Postgres | Managed (Render, Neon, Supabase) | Not self-hosted — backups are someone else's job |
| Redis | Managed, or a container with a volume | Cache only; losing it costs recomputation, not data |

Nginx terminates TLS, rate-limits coarsely, and proxies to the backend. It never proxies to
`ml-server`.

A VM at 2 vCPU and 4 GB runs backend, worker and inference comfortably. Inference is the memory
consumer: 22 ADMET models plus the retrosynthesis model is roughly 500 MB–1 GB resident per
worker, so 4 GB supports about three concurrent inference workers. That number is what the
backend's concurrency cap must be set to.

Inference is CPU-bound and benefits from cores, not RAM beyond that. If a single molecule takes
longer than ~0.5 s for the ADMET profile alone, check that PyTorch is not thread-thrashing — set
`OMP_NUM_THREADS` and `torch.set_num_threads()` deliberately rather than letting each worker
claim every core.

---

## 5. Secrets

| Secret | Where |
|---|---|
| `DATABASE_URL` | Platform environment variables |
| `REDIS_URL` | Same |
| `OBJECT_STORAGE_KEY` | Same, read only at container start |
| API keys for collaborators | Hashed in Postgres, never in env |
| `MODEL_VERSION` | Environment, not a secret |

No `.env` in git. `.env.example` lists every variable with a dummy value, and `config.js` fails at
boot if one is missing — a missing variable should be a startup crash, not a 500 three hours later.

---

## 6. Backups

| What | Risk if lost | Policy |
|---|---|---|
| Postgres | Predictions and jobs gone; recomputable but slow | Managed provider's daily backup, plus a weekly `pg_dump` to object storage |
| Redis | Nothing — cache only | None |
| Released model weights | A GPU-day to retrain | Mirrored to object storage at release. **This is the one that matters.** |
| Run checkpoints on the laptop | A GPU-day | See [19-DATA-LIFECYCLE](19-DATA-LIFECYCLE.md) |
| `ml/results/*.parquet` | The entire write-up | Committed to git. Already safe. |
| Model cards | Provenance of every number | Committed to git. Already safe. |

The pattern worth noticing: everything cheap to lose is in git, everything expensive to lose goes
to object storage, and nothing important lives only on one laptop.

---

## 7. Power and connectivity

Local realities that belong in the infrastructure doc rather than being rediscovered at 2 a.m.

- **Outages during training.** The grid script is resumable and skips completed
  `(dataset, config, seed)` triples. A charged laptop battery is the UPS. Start long sweeps with
  it charged.
- **Sleep kills runs.** Disable suspend before an overnight grid: `systemd-inhibit`, or set
  `HandleLidSwitch=ignore`.
- **Thermals, not VRAM, are the limit.** A Victus chassis throttles under multi-hour load. Runs get
  slower, not wrong. Elevate the laptop; run sweeps overnight.
- **Metered or intermittent connection.** Dataset downloads happen once and are cached;
  featurisation and training are fully offline. Only the initial TDC and USPTO pulls need the
  network.
- **Deploys from a mobile connection.** Build images on the server or in CI, not locally —
  pushing an 8 GB training image over a 4G link is not a plan.

---

## 8. Observability

Small, because the system is small.

| Signal | Mechanism |
|---|---|
| Logs | Structured JSON, request id propagated from Express into `ml-server` |
| Health | `/healthz` liveness, `/readyz` checks Postgres and inference |
| Uptime | Uptime Kuma or the platform's own check against `/readyz` |
| Metrics | Optional: Prometheus on `/metrics` — request rate, inference latency, cache hit rate, breaker state |
| Errors | Platform logs are sufficient at this scale. Sentry only if it becomes noisy. |

The one metric worth watching from day one is **cache hit rate**. If it is low, either the
canonicalisation is wrong or people are submitting genuinely novel molecules — and those are very
different situations.

---

## 9. Structure

```text
infra/
├─ docker/
│  ├─ ml-train.Dockerfile        # CUDA, full training tree
│  ├─ ml-server.Dockerfile        # slim, inference extra only
│  ├─ backend.Dockerfile
│  └─ worker.Dockerfile
├─ compose/
│  ├─ docker-compose.yml
│  └─ docker-compose.prod.yml
├─ nginx/
│  ├─ nginx.conf
│  └─ ratelimit.conf
└─ scripts/
   ├─ deploy-backend.sh
   ├─ deploy-frontend.sh
   ├─ deploy-inference.sh
   ├─ backup-postgres.sh
   ├─ upload-release.sh          # push a release to object storage
   └─ restore-check.sh           # restore the latest backup into a scratch DB and count rows
```

`restore-check.sh` exists because an untested backup is not a backup. Run it monthly.

## 10. Rules

- Training never runs in Compose. It is not a service.
- The serving image contains no CUDA, no Lightning, no Optuna, no MLflow.
- Weights are fetched at startup, never baked into an image.
- `ml-server` is never exposed publicly, and never reachable without TLS and a shared secret when it is not on a private network.
- Frontend and backend deploy by separate scripts, always.
- Every environment variable appears in `.env.example`, and a missing one crashes at boot.
- Restore is tested, not assumed.
