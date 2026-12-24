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
| — | [ADRs](docs/adr/) | Architecture decision records, with the reasoning |

---

## The one-paragraph summary

ADMET datasets are small — fifteen of the twenty-two have fewer than 2,000 compounds. That single
fact drives every decision here. A gradient-boosted tree on molecular fingerprints is the control
model, not a formality, and it frequently wins. The deep-learning contribution is not "beat the
tree"; it is a clean, honest answer to *which molecular representation each ADMET property depends
on*, evidenced by an ablation grid and by the learned gate weights of a three-branch fusion model.

---

## Repository layout

A monorepo of six directories: `ml/` (Python), `backend/` (Node + Express), `frontend/` (Next.js),
`infra/`, `data/` and `docs/`. No TypeScript anywhere. Phases 1–5 touch only `ml/`; the rest stay
empty until phase 6. The layout is in [08-REPO-STRUCTURE](docs/08-REPO-STRUCTURE.md); the reasoning
is in [ADR-0008](docs/adr/0008-monorepo-shape.md) and
[ADR-0009](docs/adr/0009-node-backend-python-inference.md).

Python lives only inside `ml/`. The Node backend never loads a model — it calls a small Python
inference service over the internal network.

## Hardware

Training runs locally: HP Victus, NVIDIA RTX 3050 or 3060 (4–6 GB VRAM), 32 GB RAM, Ubuntu. No
rented compute is required for any part of this project.

## Quick start

```bash
git clone <repo> && cd ADMET-drug-prdiction/ml
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

admet data download          # pull the TDC ADMET benchmark group
admet data prepare           # clean, canonicalise, featurise to disk
admet train baseline         # XGBoost control, all 22 endpoints
admet train model --config configs/train.yaml
admet eval ablation          # the full grid
```

## Status

Pre-implementation. Documentation complete, directory scaffold in place, no code written yet.
`ml/pyproject.toml`, the Hydra configs and `backend/openapi.yaml` do not exist yet, so the quick
start above does not run.
