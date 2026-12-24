# 16 — Backend

Node 22, Express 5, plain JavaScript, ESM. Owns the HTTP surface, persistence, caching, queueing
and rate limiting. Loads no model — it calls the Python inference service. See
[ADR-0009](adr/0009-node-backend-python-inference.md).

---

## 1. Accounts: no, and here is why

**v1 ships with no user accounts, no login, no passwords.**

The reflex is to add auth because real applications have it. Here it would be work with no
beneficiary. Accounts mean password hashing, email verification, reset flows, session or token
management, an account-recovery path, and a new security surface — all to protect what? A user
submits a SMILES string and gets numbers back. There is nothing per-user worth saving yet, so
there is nothing for an account to hold.

Three things usually justify accounts. None applies:

| Reason to add accounts | Applies here? |
|---|---|
| Per-user data worth persisting | No. Predictions are deterministic given a model version — the cache is the history. |
| Paid tiers or quotas per person | No. |
| Submissions are confidential to the submitter | **Possibly** — see the IP warning below |

### What replaces it

| Need | Mechanism |
|---|---|
| Stop abuse | IP rate limiting at Nginx and again in Express |
| Let someone return to a batch result | Unguessable job id (UUIDv4) in the URL — a capability link |
| Gate the API for a collaborator | **API keys**, not accounts: a random token in `Authorization`, one row in a table, revocable |
| Admin actions | A separate key with an admin scope |

API keys give 90% of the control of accounts for 5% of the work, and involve storing no password.

### The one real argument for accounts

A chemist submitting an unpublished structure is disclosing intellectual property to your server.
That is a genuine concern in this domain and worth taking seriously even in a demo.

Handle it in v1 with honesty rather than machinery: a visible line on the page saying submitted
structures are logged, and a documented retention policy. If the tool is ever used with real
proprietary compounds, that is the moment accounts, encryption at rest and a deletion endpoint
become necessary — and the right moment to build them, not before.

Recorded as [ADR-0011](adr/0011-no-user-accounts.md).

---

## 2. Endpoints

### Prediction

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `POST` | `/v1/predict` | none | One molecule, synchronous, full profile |
| `POST` | `/v1/validate` | none | Parse and canonicalise a SMILES without running the model. Cheap; used by the UI as you type. |
| `POST` | `/v1/resolve` | none | Turn a drug or compound name into candidate structures. Does not predict. |
| `POST` | `/v1/predict/batch` | none | Multipart file or JSON array. Returns `202` and a job id. |

### Name resolution

The model reads structure, so a name alone is useless to it. `/v1/resolve` is the step in front:
text in, candidate structures out. It never predicts — resolution and prediction stay separate
calls so the user can confirm what was found before anything is computed.

```
POST /v1/resolve   { "query": "Panadol Extra" }
```

```json
{
  "query": "Panadol Extra",
  "kind": "combination_product",
  "components": [
    { "name": "paracetamol", "smiles": "CC(=O)Nc1ccc(O)cc1",
      "inchikey": "RZVAJINKPMORJF-UHFFFAOYSA-N", "source": "pubchem", "cid": 1983,
      "confidence": "high" },
    { "name": "caffeine", "smiles": "CN1C=NC2=C1C(=O)N(C)C(=O)N2C",
      "inchikey": "RYYVLZVUVIJVGH-UHFFFAOYSA-N", "source": "pubchem", "cid": 2519,
      "confidence": "high" }
  ],
  "warning": "This is a brand name for a combination product. Each component is predicted separately. Dose and formulation are not represented in a structure and are outside what this model can assess."
}
```

#### Sources, in order

| Order | Source | Handles | Call |
|---|---|---|---|
| 1 | Local cache (Postgres) | Anything resolved before | — |
| 2 | OPSIN | Formal IUPAC names | Offline library, no network, no rate limit |
| 3 | PubChem PUG-REST | Common names, brands, synonyms, CIDs | `/rest/pug/compound/name/{name}/property/SMILES,Title/JSON` |

Try OPSIN first for anything that parses as IUPAC — it is instant, offline, and unambiguous. Fall
through to PubChem for everything else.

PubChem renamed its SMILES property fields relatively recently; confirm whether the current field
is `SMILES` or `CanonicalSMILES` against the live PUG-REST documentation before wiring it, and
handle both.

#### Rules

| Rule | Reason |
|---|---|
| Resolution never triggers prediction | The user confirms the structure first. Always. |
| Every result carries a confidence and its source | A brand-name match is weaker evidence than a CID match |
| Multiple matches are all returned, never auto-picked | Synonyms collide, and brand names differ by country |
| Combination products return every component, flagged | Panadol Extra is two molecules, not one |
| Resolutions are cached by normalised query string | PubChem asks for no more than ~5 requests per second; cache aggressively and throttle |
| A PubChem outage degrades resolution only | `/v1/predict` with a SMILES keeps working |
| Never resolve silently inside `/v1/predict` | A wrong resolution would produce confidently wrong output with no visible error |

#### What it cannot do

A compound synthesised last week has no name and is in no database. Resolution returns nothing,
which is correct. SMILES is the real interface; name lookup is a convenience for known drugs, and
precisely the compounds this tool is most useful for will never have an entry.

### Jobs

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/v1/jobs/{id}` | capability | Status, progress, results when done |
| `GET` | `/v1/jobs/{id}/download` | capability | Results as CSV |
| `DELETE` | `/v1/jobs/{id}` | capability | Cancel a running job, delete its results |

### Metadata

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/v1/endpoints` | none | The 22 endpoints: name, ADMET stage, task type, units, test metric, training-set size |
| `GET` | `/v1/models` | none | Available versions |
| `GET` | `/v1/models/{version}` | none | The full model card |

`/v1/endpoints` matters more than it looks. It is how the frontend knows that `Caco2_Wang` is an
absorption regression endpoint in log cm/s with a test MAE of 0.33 — rather than hardcoding
twenty-two labels that drift out of date the next time a model ships.

### Operational

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/healthz` | Process alive. No dependency checks. |
| `GET` | `/readyz` | Postgres reachable **and** inference service responding |
| `GET` | `/v1/openapi.yaml` | The contract |
| `GET` | `/docs` | Swagger UI |
| `GET` | `/metrics` | Prometheus, if monitoring is added |

### Admin (API key, admin scope)

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/admin/models/{version}/activate` | Point the service at a new model release |
| `GET` | `/v1/admin/jobs` | List jobs for operational triage |

---

## 3. Where the time actually goes

Not in Node, and not on the wire. Every millisecond below is inference arithmetic.

| Step | Typical cost, CPU | Note |
|---|---|---|
| RDKit parse, canonicalise, ECFP4, descriptors | 5–15 ms | Negligible |
| Applicability domain (Tanimoto vs training set) | ~5 ms | Packed-bit numpy over ~50k fingerprints |
| 22 ADMET forward passes | 150–400 ms | Each model is 1.5–5M parameters on a 25-atom graph. Small. |
| Drug-likeness (QED, SAscore, Lipinski) | ~10 ms | Deterministic RDKit |
| **Retrosynthesis beam search** | **1–3 s** | The expensive one, by an order of magnitude |

**ADMET alone is a sub-half-second request.** Feasibility is what makes it seconds, and for a
structural reason: beam search is autoregressive. Up to 150 sequential decode steps, each a
forward pass through a 3-layer LSTM with attention across 10 beams, and no step can start before
the one before it finishes. There is nothing to parallelise within a single molecule.

These are estimates to confirm with a benchmark in phase 6, not measurements. The 500 ms budget in
[02-SRS](02-SRS.md) NFR-7 is set from this table.

### Consequence: feasibility is opt-in

```
POST /v1/predict  { "smiles": "...", "feasibility": false }   default — ~0.4 s
POST /v1/predict  { "smiles": "...", "feasibility": true }    ~2 s
```

Most users want the ADMET profile. Charging everyone two seconds for a verdict they did not ask
for is the wrong default. Batch runs make the same choice at job level.

### Consequence: single-task models cost 22× at inference

Training one model per endpoint ([ADR-0007](adr/0007-single-task-before-multitask.md)) is right
for the research. It means 22 forward passes at serve time where a joint multi-task model would
need one. If the multi-task experiment in phase 5 performs comparably, prefer it for the release
— the research argument and the serving argument point in opposite directions, and the serving
one only matters once there is a server.

---

## 4. Calling the inference service

The upstream is CPU-bound, slower than a database, and can die. That shapes the client. None of
this is about Node being weak — a Python or Go backend calling the same service would need every
one of these. Node is in fact well suited to it: the backend does no CPU work, only I/O, which is
precisely what its event loop is good at.

| Concern | Decision |
|---|---|
| Timeout | 10 s single without feasibility, 20 s with, 120 s per batch chunk of 100 |
| Retries | **One retry, only on connection failure or 503.** Never on timeout — the upstream is probably still computing, and retrying doubles its load at the worst moment. |
| Circuit breaker | Five consecutive failures opens it for 30 s. One hung Python process must not consume every Node connection. |
| Concurrency cap | A semaphore limiting in-flight calls to the inference service's worker count. Queue in Node, where queueing is free, not inside a CPU-bound Python process. |
| Backpressure | At the cap, `/v1/predict` returns `503` with `Retry-After`. |
| Degraded mode | Breaker open: prediction returns `503`; cached results, job status and metadata keep working. |

The concurrency cap is the one with teeth. A Python process holding 22 ADMET models plus the
retrosynthesis model is roughly 500 MB–1 GB resident, so a 4 GB instance runs perhaps three
workers. Three concurrent requests is the real capacity, and Node must know that number rather
than discovering it by exhausting the upstream.

Batching is the throughput lever: `/infer` accepts an array, so the worker sends 100 molecules per
call rather than making 100 calls.

### Service-to-service authentication

"Internal network only" holds when the backend and the inference service share a private network —
the same Compose project, the same VM, or a platform private network. **When they are hosted
separately and traffic crosses the public internet, that assumption is gone** and the inference
service needs its own protection:

| Measure | Detail |
|---|---|
| Shared secret | `X-Internal-Key` header, a long random value in both environments, compared in constant time. The minimum. |
| Network allowlist | Restrict `ml-server` to the backend's egress IP where the platform allows it |
| TLS | Required. Never plain HTTP across the internet, even for a demo. |
| Never public | `ml-server` is not linked from anywhere and is never called by the browser |

Check which case applies before deploying. Two Render services in the same account can usually
talk over a private network; two unrelated hosts cannot.

## 5. Caching

```
key    pred:{model_version}:{inchikey}
value  the full profile JSON
ttl    none — a new model version produces a new key
```

Keyed on InChIKey, not the raw input, so the same molecule written two ways hits once. Computed
after canonicalisation, which is why `/v1/validate` exists as a separate cheap path.

Cache before the database write, not after: a hit should cost one Redis round trip.

---

## 6. Batch ingestion

Express parses the file. The inference service never learns what a spreadsheet is.

| Format | Handling |
|---|---|
| `.csv`, `.tsv` | Parse, find the SMILES column by header name or let the user pick |
| `.xlsx` | Same, via `xlsx`; first sheet unless specified |
| `.txt` | One SMILES per line |
| `.pdf` | **Text-extractable SMILES only.** Extract, show the user exactly what was found, require confirmation before running. |
| Drawn structures in a PDF or image | **Rejected.** Optical structure recognition is a separate deep-learning problem with its own error rate. Out of scope — say so in the error message. |

Limits: 10 MB, 10,000 rows. Both configurable, both enforced before parsing begins.

### Job lifecycle

```
POST /v1/predict/batch
      parse file, extract SMILES column
      validate every row with RDKit.js, mark failures, do not abort
      insert job (status=queued, total=N)
      return 202 + job id
            │
      worker claims the job
            │  SELECT ... FOR UPDATE SKIP LOCKED
      for each chunk of 100:
            check Redis for each molecule
            send the misses to /infer as one array
            write results, update completed count
            │
      status=done  (or failed, with the error recorded)
```

Progress is a row count, so the UI can show "3,400 of 10,000". Partial results are readable while
the job runs — a 10,000-row job takes minutes and the user should not stare at a spinner.

Invalid rows do not fail the job. They come back in the results with an error string in place of
predictions, so the user learns which three of their 10,000 structures were malformed.

---

## 7. Errors

One shape, everywhere:

```json
{ "error": { "code": "invalid_smiles", "message": "Could not parse SMILES at row 42",
             "details": { "row": 42, "value": "C1CC" } } }
```

| Code | HTTP | Meaning |
|---|---|---|
| `invalid_smiles` | 422 | RDKit could not parse or sanitise |
| `name_not_found` | 404 | No structure matched the query. Likely a novel compound — ask for SMILES. |
| `name_ambiguous` | 300 | Several distinct structures matched; candidates returned for the user to choose |
| `resolver_unavailable` | 503 | PubChem unreachable. SMILES input still works. |
| `unsupported_input` | 422 | Biologic, mixture, or a drawn structure in a PDF |
| `file_too_large` | 413 | Over the limit |
| `too_many_rows` | 422 | Over the row cap |
| `rate_limited` | 429 | With `Retry-After` |
| `inference_unavailable` | 503 | Breaker open or upstream down |
| `job_not_found` | 404 | Unknown or deleted job id |
| `internal_error` | 500 | Nothing else leaks — no stack traces in responses |

---

## 8. Rate limiting

Request counts are the wrong unit when one request is a molecule and another is ten thousand.

| Limit | Value |
|---|---|
| `/v1/predict` | 60 per minute per IP |
| `/v1/predict/batch` | 5 per hour per IP |
| Molecules per hour per IP | 20,000, counted across both routes |
| `/v1/validate` | 300 per minute per IP — it is cheap |
| `/v1/resolve` | 30 per minute per IP, and globally throttled to 5 requests/second against PubChem |
| With an API key | Per-key limits, higher, configurable |

Nginx handles the coarse layer; Express handles the molecule-count layer, since only it knows how
many rows a file contained.

---

## 9. Validation

`ajv` compiled against `backend/openapi.yaml`, on both sides of every request. There is no
TypeScript, so this is the only thing standing between you and a frontend that renders
`undefined`. Response validation runs in development and in CI; a handler whose output violates
its own schema fails the test suite.

---

## 10. Structure

```text
backend/
├─ package.json
├─ openapi.yaml
├─ src/
│  ├─ server.js
│  ├─ config.js              # env parsing, fails fast on a missing variable
│  ├─ routes/                # predict, resolve, batch, jobs, models, endpoints, health, admin
│  ├─ controllers/           # request → service call → response shape
│  ├─ services/
│  │  ├─ inference.js        # the resilient client: timeout, retry, breaker, semaphore
│  │  ├─ cache.js
│  │  ├─ jobs.js
│  │  ├─ resolve.js          # OPSIN then PubChem, cached, throttled
│  │  └─ files.js            # csv, xlsx, txt, pdf-text parsing
│  ├─ db/
│  │  ├─ pool.js
│  │  ├─ queries/            # plain SQL, one file per table
│  │  └─ migrations/
│  ├─ middleware/            # validate, error, ratelimit, apikey, requestId
│  └─ lib/chem.js            # RDKit.js — validation and canonicalisation only
├─ worker/index.js
└─ tests/
   ├─ contract.test.js       # every response validates against openapi.yaml
   ├─ no-python.test.js      # dependency tree contains no model runtime
   └─ inference-client.test.js
```

## 11. Rules

- Plain SQL through `pg`. No ORM — the schema is six tables and the queries are not interesting.
- Every request carries a request id, propagated to the inference service and into every log line.
- Structured JSON logs. No `console.log` in route handlers.
- `config.js` validates the environment at boot and exits on a missing variable. Never
  `process.env.FOO` scattered through the code.
- No stack traces in responses, ever.
- Migrations are forward-only and run before the server starts.
- Name resolution and prediction are always separate requests. No endpoint does both.
