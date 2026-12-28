# ADMET-DL

Deep-learning prediction of ADMET properties and synthetic feasibility from molecular structure.

A rebuild of the final-year project *Development of a DL-based model for analysis of the molecular
structure of drugs to accelerate the production of new drugs* (Adejare Adedayo Adekunle, Landmark
University, 2024). The original scope and the three-architecture approach are kept. The data, the
labels and the implementation are rebuilt from scratch.

---

## What this is

Given one molecule as a SMILES string, predict:

1. **22 ADMET endpoints** — absorption, distribution, metabolism, excretion and toxicity properties,
   using three neural encoders (GNN, LSTM, CNN) fused at the end.
2. **Synthetic feasibility** — whether the molecule can plausibly be made, via one-step
   retrosynthesis with a sequence-to-sequence LSTM.
3. **Drug-likeness** — QED, Lipinski, SAscore. Computed deterministically with RDKit, not predicted.

Feasibility is the half the 2024 project promised and never built; it has its own specification in
[13-FEASIBILITY](docs/13-FEASIBILITY.md).

---

## Read the docs in this order

| # | Document | What it answers |
|---|---|---|
| — | [CLAUDE.md](CLAUDE.md) | Working rules for any agent or developer touching this repo. **Read first.** |
| 01 | [PRD](docs/01-PRD.md) | Why this exists, who it is for, what counts as done |
| 02 | [SRS](docs/02-SRS.md) | Functional and non-functional requirements, numbered and testable |
| 03 | [Architecture](docs/03-ARCHITECTURE.md) | System and model architecture, data flow, tensor shapes |
| 04 | [Data](docs/04-DATA.md) | Which datasets, where from, schema, cleaning, splits |
| 05 | [Models](docs/05-MODELS.md) | Layer-by-layer specification of every model and baseline |
| 06 | [Evaluation](docs/06-EVALUATION.md) | Metrics, protocol, leakage rules, ablation grid |
| 07 | [Project plan](docs/07-PROJECT-PLAN.md) | Six phases, deliverables, gates |
| 08 | [Repo structure](docs/08-REPO-STRUCTURE.md) | Both layouts: research-only now, product monorepo from phase 6 |
| 09 | [Experiment protocol](docs/09-EXPERIMENT-PROTOCOL.md) | Configs, seeds, tracking, reproducibility |
| 10 | [Serving](docs/10-SERVING.md) | API, database, deployment (optional phase 6) |
| 11 | [Glossary](docs/11-GLOSSARY.md) | Chemistry and ML terms used throughout |
| 12 | [Risks](docs/12-RISKS.md) | Risk register and the specific traps in this problem |
| 13 | [Feasibility](docs/13-FEASIBILITY.md) | The retrosynthesis subsystem — data, model, verdicts, evaluation |
| 14 | [Model artefacts](docs/14-MODEL-ARTIFACTS.md) | Saving trained models: tiers, retention, versioning, model cards |
| 15 | [Scope and limits](docs/15-SCOPE-AND-LIMITS.md) | What it works on, what it cannot do, what may be claimed |
| 16 | [Backend](docs/16-BACKEND.md) | Express API: endpoints, name resolution, resilience, error codes |
| 17 | [Frontend](docs/17-FRONTEND.md) | Next.js app: routes, components, the name-confirmation flow |
| 18 | [Infra](docs/18-INFRA.md) | Containers, Compose, nginx, deployment scripts |
| 19 | [Data lifecycle](docs/19-DATA-LIFECYCLE.md) | What is regenerable, what is backed up, what leaves the machine |
| 20 | [CI](docs/20-CI.md) | Six path-filtered workflows and what each gates |
| 21 | [Strategy](docs/21-STRATEGY.md) | Two-stage training, per-endpoint targets, where the room actually is |
| 22 | [Baseline results](docs/22-BASELINE-RESULTS.md) | The XGBoost control across 22 endpoints, beside the published leaderboard |
| 23 | [Model results](docs/23-MODEL-RESULTS.md) | Generated tables: GNN, DNN and fusion against the baseline |
| — | [ADRs](docs/adr/) | Architecture decision records, with the reasoning |

---

## The one-paragraph summary

ADMET datasets are small — fifteen of the twenty-two have fewer than 2,000 compounds. That single
fact drives every decision here. A gradient-boosted tree on molecular fingerprints is the control
model, not a formality, and **it wins**: measured across all 22 endpoints, a plain fingerprint
network beats both learned encoders 22 times out of 22. The deep-learning contribution was never
"beat the tree"; it is a clean, honest answer to *which molecular representation each ADMET
property depends on*, evidenced by an ablation grid and by the learned gate weights of a
three-branch fusion model — plus a synthetic-feasibility flag with a stated, and unflattering,
accuracy. Every number here was produced before it was written down, and the losses are reported
as losses.

---

## Repository layout

A monorepo of six directories: `ml/` (Python), `backend/` (Node + Express), `frontend/` (Next.js),
`infra/`, `data/` and `docs/`. No TypeScript anywhere. The layout is in
[08-REPO-STRUCTURE](docs/08-REPO-STRUCTURE.md); the reasoning is in
[ADR-0008](docs/adr/0008-monorepo-shape.md) and
[ADR-0009](docs/adr/0009-node-backend-python-inference.md).

The repository was scaffolded directly in the product monorepo layout, so all six directories exist
now and the phase-6 migration will not happen. The modelling work in phases 1–5 still happens
entirely inside `ml/`; `backend/` and `frontend/` hold their scaffold and are not on the critical
path until phase 6.

Python lives only inside `ml/`. The Node backend never loads a model — it calls a small Python
inference service over the internal network.

## Hardware

Training runs locally: HP Victus, NVIDIA RTX 3060 Laptop (6 GB VRAM), 32 GB RAM, Ubuntu. No
rented compute is required for any part of this project.

## Quick start

Dependencies are managed with [uv](https://docs.astral.sh/uv/), not pip — the lockfile is committed
and pinned (R-3 in [09-EXPERIMENT-PROTOCOL](docs/09-EXPERIMENT-PROTOCOL.md)).

```bash
git clone <repo> && cd ADMET-drug-prdiction/ml
uv sync --extra dev                 # creates .venv from the committed lockfile

uv run admet data download          # pull the TDC ADMET benchmark group into ../data/raw
uv run admet data prepare           # clean, canonicalise, featurise to disk
uv run admet data gate              # phase 1 gate checks; non-zero on failure
uv run admet baseline               # XGBoost control, all 22 endpoints
uv run admet train model data=bbb_martins model=fusion_all seed=0
uv run admet eval ablation          # the full grid
```

Every run is a Hydra config, never an edited module. Options are group overrides
(`data=`, `model=`, `trainer=`), not flags — see
[09-EXPERIMENT-PROTOCOL](docs/09-EXPERIMENT-PROTOCOL.md). From the repository root, `make help`
lists the equivalent targets across all three toolchains.

> **`torch` is pinned below 2.16.** Version 2.16 removed `torch.jit.script` from the public
> namespace and `torch-geometric` 2.8.1 — the latest release — calls it at import. The cap is
> recorded with its reasoning in `ml/pyproject.toml` and should be lifted once PyG supports 2.16.
> CUDA support is unaffected.

## Figures

Every figure is regenerated from a committed record by tooling, never edited by hand (R-6), and a
zero-byte file counts as missing rather than drawn (§7b):

```bash
admet eval plots                 # ablation grid, gate heatmap, loss curves, published gap
admet feasibility plots          # training curve, top-k vs published, beam fix, verdict ceiling
```

| figure | what it shows |
|---|---|
| `results/figures/feasibility_topk.png` | our top-k against every published class-unknown baseline — the loss, at a glance |
| `results/figures/feasibility_training.png` | the retrain's loss and token-accuracy curve, with the selected epoch marked |
| `results/figures/feasibility_beam_fix.png` | what the beam-termination bug cost, and the evidence the fix is complete rather than merely large |
| `results/figures/feasibility_verdict.png` | the verdict distribution beside the proof that the dead bucket is the catalogue's fault, not the model's |
| `results/figures/ablation_grid.png` | per-endpoint performance across every branch configuration |
| `results/figures/published_gap.png` | our scores against published leaderboard entries |

Both commands **fail** if a figure could not be drawn. `--allow-missing` makes accepting a gap an
explicit decision rather than the default.

---

## Status

**Phases 1–4 complete: data pipeline, XGBoost control, the three-branch fusion model, and the
feasibility subsystem.** Serving and the frontend remain.

The headline results are losses, and they are the substance rather than the embarrassment
(CLAUDE.md §4):

| question | answer | where |
|---|---|---|
| Does the fusion model beat the tree? | **No.** A plain fingerprint network beats both learned encoders on 22 endpoints out of 22. | [23-MODEL-RESULTS](docs/23-MODEL-RESULTS.md) |
| Does the retrosynthesis model match published work? | **No.** Top-1 29.9% against 37.3–52.9 published in the comparable setting. | [23-MODEL-RESULTS](docs/23-MODEL-RESULTS.md) |
| Can the product say "this can be made"? | **Not yet** — the verdict ships two-way, because the stand-in catalogue cannot return `feasible` even for a perfect prediction. | [ADR-0016](docs/adr/0016-two-way-feasibility-verdict.md) |

| Area | State |
|---|---|
| Documentation | 23 documents, 16 ADRs. Every behavioural claim names the test that proves it, enforced in CI by `ml/scripts/check_doc_claims.py` |
| Raw data | All 22 TDC benchmarks, hash-verified — see the provenance note below |
| Cleaning | Parse, salt-strip, neutralise, canonicalise, InChIKey, dedupe, scaffold, tag; 883 drops, every one with a reason and the row arithmetic asserted |
| Featurisers | Graph (GINE), chemistry-aware tokens, ECFP4, RDKit descriptors |
| Splits | TDC's split used as supplied; scaffold-disjoint validation carved per seed |
| Phase 1 gate | **9/9 passing** (`admet data gate`) |
| XGBoost control | Implemented and evaluated across all 22 endpoints, before any neural code — [22-BASELINE-RESULTS](docs/22-BASELINE-RESULTS.md) |
| Fusion model | Three branches (descriptors, graph, MiniMol embeddings) with a learned gate. **Reported as a loss**: fusion does not pay |
| Feasibility | LSTM seq2seq on the canonical USPTO-50k partition. Top-k measured against baselines extracted locally from each paper's PDF |
| Reproducibility | Bit-exact for configs with no train-time message passing (R-1); graph configs' run-to-run spread is **measured, not bounded** (R-7) |
| Figures | 17, all regenerated by `admet eval plots` and `admet feasibility plots` — never edited by hand (R-6) |
| Serving, frontend | **Not implemented** |
| Tests | **697 passing**, zero failures. `ruff`, `ruff format`, `mypy` and the doc-claims gate all clean |
| CI | Six workflows. Unimplemented behaviour is declared pending (`xfail` / `todo`), not silently passing |

### What the project is actually for, given that the headline is a loss

The deliverable was never "beat the tree". It is a clean answer to *which molecular representation
each ADMET property depends on*, plus a feasibility flag **with a stated accuracy**. Both are
delivered. The losses are informative because the controls were built first and the test splits
were guarded — which is also why the numbers can be trusted in the direction they point.

Four findings are worth more than the metrics, and all four are failures of *process* that the
repository's own rules caught:

- **A beam search that threw the answer away.** Every top-k would have been 0.0000 on a model with
  94% validation token accuracy, with `ruff`, `mypy` and unit tests all green. It surfaced only
  because §7b forced the evaluation command to produce a verified artefact.
- **A verdict threshold compared against the wrong scale.** `MIN_CONFIDENCE` was a probability
  tested against a log-probability, so a fully purchasable candidate returned `unknown`. The
  function was called from tests only, and every test fed it a fabricated number.
- **A caveat asserting a check that never ran.** `one_step_short` told 4,885 of 4,907 products
  that a fragment "is not a catalogued building block" when no catalogue had been consulted.
- **A command reachable one way and not the other.** `feasibility plots` was defined below the
  `__main__` guard: it worked via the console script and reported `No such command` under
  `python -m`.

### Data provenance — read before trusting a number

Harvard Dataverse, the sole host of every TDC dataset, is offline for Harvard's winter break and is
expected back in the week of 4 January 2027. `admet data download` therefore cannot reach the
official source, and `data/raw/` was populated from a verbatim mirror instead. The archive and its
SHA-256 manifest are retained in `data/raw/` for audit, and the evidence that it matches official
TDC is recorded in [12-RISKS](docs/12-RISKS.md) **R-14** — including the check that carries the
weight, that 9 of the 22 datasets reproduce TDC's published compound counts exactly once duplicate
SMILES are collapsed.

Until the official archive is re-downloaded and its hash confirmed, **no result from this data may
be described as leaderboard-comparable.** R-14 is the only open, currently-realised risk in the
register.
