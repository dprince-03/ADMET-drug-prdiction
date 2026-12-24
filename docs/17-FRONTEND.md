# 17 — Frontend

Next.js App Router, plain JavaScript, no TypeScript. Deployed separately from the backend.

The hard problem here is not layout. It is **showing 22 numbers, computed with four different
metrics, some trained on 475 compounds, without any of them reading as a fact.**

---

## 1. Pages

| Route | Purpose |
|---|---|
| `/` | Single molecule: paste a SMILES, see the full profile |
| `/batch` | Upload a file, watch progress, download results |
| `/jobs/[id]` | A batch result, reachable by its capability link |
| `/about` | What the model is, what it is not, how it was evaluated |
| `/methods` | The model card for the active version, rendered |

Five routes. No dashboard, no settings, no account pages — there are no accounts
([16-BACKEND](16-BACKEND.md) §1).

`/about` is not filler. A tool that outputs toxicity numbers needs a page saying what those
numbers are worth, and it is the first thing a careful visitor opens.

---

## 2. The honesty rules

These are correctness requirements, not style preferences. A misread prediction is the failure
mode this interface exists to prevent.

| Rule | Why |
|---|---|
| Every prediction shows its endpoint's test metric **inline**, not in a tooltip | A number you have to hover to qualify is a number most people read unqualified |
| Classification outputs are labelled as probabilities, never as yes/no | 0.83 is not "penetrates the blood–brain barrier" |
| Regression outputs always carry units | `-4.52` means nothing; `-4.52 log cm/s` means something |
| Out-of-domain results get a banner above the results, not a badge beside them | It applies to the whole profile, not one row |
| Endpoints with small training sets are visually demoted | DILI (475 compounds) must not look as solid as CYP2D6 (13,130) |
| Where the XGBoost baseline beat the neural model, the displayed number is the baseline's | Shipping the weaker model because it is the interesting one is dishonest |
| The feasibility verdict always displays its top-1 accuracy beside it | A coin flip presented plainly is a lie |
| `unknown` is rendered as "no valid route found", never as "cannot be made" | It is a statement about the model, not the molecule |
| The research-use disclaimer is on the page, not in a footer nobody reads | — |

### Visual demotion, concretely

Three confidence tiers, driven by training-set size and test metric, both already available from
`/v1/endpoints`:

```
strong    n > 5000, metric good     full opacity, normal weight
moderate  n 1000–5000               full opacity, metric shown in stronger type
weak      n < 1000                  reduced opacity, "small training set (475)" label inline
```

Never hide a weak prediction. Show it, and show why it is weak.

---

## 3. Components

| Component | Responsibility |
|---|---|
| `CompoundInput` | Accepts either a SMILES string or a name. Detects which, routes to `/v1/validate` or `/v1/resolve`. |
| `ResolveConfirm` | Shows candidate structures with drawings; the user picks before anything is predicted |
| `MoleculeViewer` | RDKit.js in the browser renders the structure to SVG. No round trip. |
| `AdmetTable` | 22 rows grouped by stage — absorption, distribution, metabolism, excretion, toxicity — with value, units, metric, tier |
| `FeasibilityCard` | Three-state verdict, the proposed reactants, the accuracy caveat |
| `DrugLikenessStrip` | QED, Lipinski violations, SAscore. Labelled **computed, not predicted**. |
| `DomainWarning` | The out-of-domain banner, with the Tanimoto value |
| `BatchUploader` | Drag-drop, column picker, row-count preview, validation summary before submission |
| `JobProgress` | Polls `/v1/jobs/{id}`, shows "3,400 of 10,000", renders partial results as they arrive |
| `ModelCard` | Renders the active model card on `/methods` |

`DrugLikenessStrip` carries the "computed, not predicted" label deliberately. Those four numbers
are deterministic RDKit output, and conflating them with model predictions is the exact confusion
that produced the 2024 result.

## 3a. Name input

The input box takes a name or a structure, because asking a user to know the difference is a poor
greeting.

```
  user types
      │
  does it parse as SMILES?  (RDKit.js, client-side, instant)
      │
      ├── yes ──► treat as a structure, show the drawing, enable Predict
      │
      └── no  ──► POST /v1/resolve
                     │
                     ├── one confident match ──► draw it, "Did you mean paracetamol?" ──► confirm
                     ├── several matches     ──► ResolveConfirm: a card per candidate, user picks
                     ├── combination product ──► a card per component, all pre-selected, warning shown
                     └── nothing found       ──► "No structure found for that name. If this is a
                                                  new compound, paste its SMILES instead."
```

### The confirmation step is not optional

A wrong resolution produces a complete, confident, entirely wrong profile with no error anywhere.
Brand names differ by country, synonyms collide across compounds, and nothing downstream can
detect the mistake. One click on a drawn structure prevents the whole class of failure.

So: `ResolveConfirm` always renders, even for a single high-confidence match. The structure is
drawn, the source is named, and Predict stays disabled until the user confirms.

### Combination products

Panadol Extra resolves to two molecules. The UI shows both, predicts both, and presents two
profiles side by side under a banner reading roughly:

> This is a brand name covering two active compounds. Each is predicted separately. Dose,
> formulation and any interaction between them are outside what this model can assess.

That last sentence matters. A user seeing two clean profiles will otherwise assume the tool has
told them something about the product, and it has not.

---

## 4. Data flow

```
   CompoundInput ──SMILES?──► POST /v1/validate ──► canonical SMILES + parse errors
        │                                                      │
        └──name?──► POST /v1/resolve ──► ResolveConfirm ───────┤
                                                               │
        submit ──► POST /v1/predict ──► profile ──► AdmetTable, FeasibilityCard, …
                                                           │
   on mount ──► GET /v1/endpoints ──► cached in context ───┘  (names, units, metrics, sizes)
```

`/v1/endpoints` is fetched once and held in a context provider. Nothing about the 22 endpoints is
hardcoded in the frontend — labels, units, metrics and training sizes all come from the API, so a
new model release updates the UI without a frontend deploy.

State: React state and context only. No Redux, no Zustand, no React Query. There are three API
calls and one polling loop; a data-fetching library would be more code than it saves.

---

## 5. Batch flow

```
  drop file
     │
  parse client-side for preview only — row count, detected columns
     │
  user picks the SMILES column
     │
  POST /v1/predict/batch ──► 202 + job id
     │
  router.push(`/jobs/${id}`)
     │
  poll every 2s, backing off to 10s after a minute
     │
  render partial results as they arrive; download CSV when done
```

The capability link is the whole session model. Tell the user plainly: **this link is your
result — save it.** No account means no "my jobs" list, and that trade-off should be visible
rather than discovered.

---

## 6. Separate hosting

| Concern | Handling |
|---|---|
| API base URL | `NEXT_PUBLIC_API_URL`, build-time, one value per environment |
| CORS | The backend allows this origin explicitly. No wildcard, including locally. |
| No rewrites | Deliberately no Next.js proxy to the backend. It hides CORS problems in development that surface in production. |
| Rendering | Static or client-rendered. No server-side fetching of predictions — the browser calls the API directly, so no Next.js server needs backend credentials. |
| Independent deploys | A frontend deploy must work against the currently deployed backend. Additive API changes only. |

---

## 7. Accessibility and the small things

- Results are a real `<table>` with proper headers. People will paste this into reports.
- The out-of-domain banner is `role="status"`, announced rather than only coloured.
- Confidence tiers are never communicated by colour alone — there is a text label too.
- Every number is selectable and copyable. Chemists copy numbers.
- A "copy as CSV" button on the single-molecule view.
- Loading states that say what is happening: "canonicalising", "running 22 models", not a spinner.

---

## 8. Structure

```text
frontend/
├─ package.json
├─ next.config.mjs
├─ jsconfig.json
├─ src/
│  ├─ app/
│  │  ├─ layout.js
│  │  ├─ page.js                 # single molecule
│  │  ├─ batch/page.js
│  │  ├─ jobs/[id]/page.js
│  │  ├─ about/page.js
│  │  └─ methods/page.js
│  ├─ components/                # the table above
│  ├─ context/EndpointsContext.js
│  └─ lib/
│     ├─ api.js                  # the only place fetch appears
│     ├─ rdkit.js                # WASM init, module held as a singleton
│     └─ format.js               # units, significant figures, tier logic
└─ tests/
```

## 9. Rules

- `src/lib/api.js` is the only file containing `fetch`. One place for the base URL, one place for
  error handling, one place to assert response shapes.
- Assert the shape of every response before rendering. No TypeScript means nothing else will.
- RDKit.js is initialised once and held as a module singleton. It is a ~30 MB WASM download —
  load it lazily, only on routes that draw structures.
- No number is rendered without its unit or its metric.
- No hardcoded endpoint names, units or metrics. They come from `/v1/endpoints`.
- A resolved name is never predicted without an explicit user confirmation of the structure.
