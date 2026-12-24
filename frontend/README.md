# frontend

Next.js App Router, **plain JavaScript**. The browser client for ADMET-DL.

## Running it

```bash
npm ci
cp .env.example .env.local      # point NEXT_PUBLIC_API_URL at the backend
npm run dev                     # http://localhost:3000
```

The frontend is deliberately **not** in `infra/compose/docker-compose.yml`. It runs on the host
against the backend's real origin, which exercises the same cross-origin path as production
(10-SERVING §9). Bring the backend up separately with `make up`.

| Command | Does |
|---|---|
| `npm run dev` | Dev server |
| `npm run build` | Production build (Turbopack) |
| `npm test` | Vitest |
| `npm run lint` | ESLint, `next/core-web-vitals` |

## Rules this directory is held to

- **No TypeScript** (CR-8). No `tsconfig.json`, no `.ts`/`.tsx`, no generated clients. `jsconfig.json`
  carries the `@/*` path alias; an ESLint rule rejects a `.ts` import.
- **Everything goes through `src/lib/api.js`** — one place for the base URL, one place that asserts
  response shapes. No component calls `fetch`. Nothing here ever calls `ml/server` directly; the
  backend owns auth, caching, persistence and rate limiting.
- **No `rewrites`.** Proxying `/api/*` through Next hides CORS problems in development that then
  appear in production (10-SERVING §8).
- **`NEXT_PUBLIC_API_URL` is read at build time**, so each environment needs its own build.
- **RDKit.js draws, and only draws.** Canonical SMILES, QED, SAscore and descriptors come from the
  API, computed by full RDKit in Python. A value that disagrees between browser and model is a bug
  class designed out at the boundary (ADR-0009).

## The three things that travel with every prediction

15-SCOPE-AND-LIMITS §11 is the standing rule, and it is enforced in code rather than left to copy:

1. The **endpoint's test metric** — `AdmetTable` renders it in the same row as the value, with the
   training-set size, because DILI (475 compounds) and CYP2D6 (13,130) are not equally trustworthy.
2. The **applicability flag** — `DomainWarning`, above the results, never below them.
3. The **disclaimer** — in the footer of every route, and again under the results.

`src/lib/api.js` throws `ApiError("contract", …)` if a response arrives without any of them. A
missing caveat is a contract violation, not a blank to render.

## Layout

```text
src/
├─ app/
│  ├─ layout.js            # shell + the standing disclaimer
│  ├─ page.js              # single-molecule prediction
│  ├─ batch/page.js        # batch submit + job polling
│  └─ globals.css          # tokens; light and dark
├─ components/
│  ├─ MoleculeViewer.js    # RDKit.js, browser-side drawing only
│  ├─ AdmetTable.js        # 22 endpoints by stage, each with its test metric
│  ├─ FeasibilityCard.js   # three-way verdict + measured top-1 accuracy
│  ├─ DruglikenessCard.js  # computed, never predicted
│  └─ DomainWarning.js     # applicability banner
└─ lib/
   ├─ api.js               # the only boundary to the backend
   └─ endpoints.js         # display metadata for the 22 TDC endpoints
```

## Notes

- `AGENTS.md` is written and re-added by `next dev`. It is committed on Next's own advice — deleting
  it only produces a recurring uncommitted change. Set `agentRules: false` in `next.config.mjs` to
  stop it.
- `public/RDKit_minimal.{js,wasm}` are copied from `node_modules` by `scripts/copy-rdkit.mjs` on
  postinstall and are gitignored.
