# 01 — Product Requirements Document

**Project:** ADMET-DL
**Owner:** Adejare Adedayo Adekunle
**Status:** Approved, pre-implementation
**Supersedes:** the 2024 final-year project implementation

---

## 1. Problem

Bringing a drug to market takes 10–15 years and over a billion dollars, and more than half of
candidates that reach phase III fail. A large share of those failures are not failures of potency —
the molecule does bind its target — but failures of ADMET: the compound is not absorbed, is cleared
too fast, is metabolised into something harmful, or is toxic.

Measuring ADMET properties experimentally is slow and expensive, so it happens late. Predicting them
computationally from structure alone, early, is one of the highest-leverage interventions available
in early-stage discovery.

## 2. Goal

Build and honestly evaluate a deep-learning system that predicts 22 ADMET endpoints and a synthetic
feasibility flag from a molecule's SMILES string, and determine **which molecular representation
each property actually depends on**.

### 2.1 What this project is not

- Not an attempt to achieve state of the art. The datasets are too small and the leaderboard is
  competitive; a near-tie with a tuned gradient-boosted tree is a good outcome.
- Not a drug discovery pipeline. No target prediction, no docking, no molecule generation.
- Not a clinical tool. Predictions are for research triage, never for decisions about patients.

## 3. Users

| User | Need | How they use it |
|---|---|---|
| The author | A completed, defensible rebuild of the final-year project | Repository, results tables, write-up |
| A reviewer or examiner | Evidence the results are real and reproducible | Ablation grid, protocol compliance, seed variance |
| A computational chemist (hypothetical) | Fast ADMET triage of a candidate list | Batch SMILES upload, CSV of predictions with confidence flags |
| A recruiter or collaborator | Something they can look at and run | Deployed demo, README, clean repo |

## 4. Scope

### 4.1 In scope

- ADMET prediction over all 22 datasets of the TDC ADMET benchmark group
- Three neural encoders — GNN, LSTM, CNN — fused with a learned gate
- An XGBoost control model on fingerprints and descriptors
- A full ablation grid isolating each branch's contribution
- One-step retrosynthesis on USPTO-50k as a synthetic feasibility signal, with a three-way verdict ([13-FEASIBILITY](13-FEASIBILITY.md))
- Deterministic drug-likeness scoring (QED, Lipinski, SAscore) as a reporting layer
- An applicability-domain flag for out-of-distribution molecules
- Optional: a serving API and web interface

### 4.2 Out of scope

- 3D conformer generation and 3D-aware models
- Protein–ligand binding or docking
- Molecular generation or optimisation
- Multi-step retrosynthesis planning
- Proprietary or licensed datasets
- Any form of clinical validation

## 5. Success criteria

The project is complete when all of the following hold. Note that none of them is "the model is
accurate" — accuracy is an outcome to be measured and reported, not a requirement to be met.

| # | Criterion | Measured by |
|---|---|---|
| SC-1 | The XGBoost control reproduces published performance for its model class across the 22 endpoints | Comparison table against the TDC leaderboard |
| SC-2 | Every neural result is reported beside the control on the same split and seeds | Results table |
| SC-3 | The full ablation grid is complete: 5 configurations × 22 endpoints × 5 seeds | `results/ablation.parquet` |
| SC-4 | Per-branch gate weights are extracted and reported for every endpoint | `results/gates.parquet` + figure |
| SC-5 | A feasibility flag is produced for any input molecule, with its measured top-k accuracy stated | Retrosynthesis eval report |
| SC-6 | Any run reproduces from its config and seed alone | Two runs of the same config match within tolerance |
| SC-7 | No label in the pipeline is a computed function of the input molecule | Code review + `tests/test_no_computed_labels.py` |
| SC-8 | A new molecule can be scored end to end from a single command | CLI demo |
| SC-9 | The feasibility subsystem returns a three-way verdict with its measured top-k accuracy attached | `results/retro.parquet` + API response |
| SC-10 | Any released model is reproducible from its model card: commit, data hash, config, seed | `model_card.json` per release |

## 6. Non-goals that are frequently mistaken for goals

- **Beating the leaderboard.** Published entries are heavily tuned. Matching them approximately is
  success.
- **A single headline accuracy number.** The ablation grid is the result.
- **Deep learning winning.** If XGBoost wins on seventeen of twenty-two endpoints, that is the
  finding, and it is a publishable one.

Full treatment of what the system can and cannot be used for, and what may be claimed about it, is
in [15-SCOPE-AND-LIMITS](15-SCOPE-AND-LIMITS.md).

## 7. Constraints

| Constraint | Implication |
|---|---|
| Datasets are small (475–13,130 compounds) | Heavy regularisation; pretrained or frozen components; expect trees to be competitive |
| Local GPU: HP Victus laptop, NVIDIA RTX 3060 Laptop (6 GB VRAM), 32 GB RAM, Ubuntu dual-boot | Training runs locally; every run must fit in 4 GB VRAM, a deliberate ceiling below the 6 GB available. No cloud dependency. |
| Single developer, part time | Phases must be independently completable; each gate leaves a shippable state |
| Author's primary stack is JavaScript, Go and Java | Python scaffolding should be explicit and well-tested rather than clever |

## 8. Open questions

| # | Question | Blocking |
|---|---|---|
| OQ-1 | Hours per week available | Calendar only |
| OQ-2 | Whether phase 6 (serving) is in the final deliverable | Phase 6 only |

## 9. Decided

| Decision | Value | Record |
|---|---|---|
| The 2024 write-up does not constrain the implementation | Free to redesign | — |
| Exact GPU — closes OQ-3 | NVIDIA RTX 3060 Laptop, 6144 MiB, driver 595.112.07, confirmed by `nvidia-smi` on 2026-12-24. The 4 GB cap in NFR-2 stays as a deliberate ceiling. | [02-SRS](02-SRS.md) NFR-2 |
| Single-molecule latency target | 500 ms for the ADMET profile, feasibility excluded and opt-in. The original 200 ms predated any model and is unreachable with 22 single-task heads. | [02-SRS](02-SRS.md) NFR-7 |
| Repository shape | Research layout now; six-directory monorepo from phase 6 | [ADR-0008](adr/0008-monorepo-shape.md) |
| Backend stack | Node + Express, plain JavaScript; Python only in `ml/` | [ADR-0009](adr/0009-node-backend-python-inference.md) |
| Frontend | Next.js, plain JavaScript, hosted separately from the backend | [ADR-0009](adr/0009-node-backend-python-inference.md) |
| Trained models | Versioned releases with committed model cards | [14-MODEL-ARTIFACTS](14-MODEL-ARTIFACTS.md) |
| All three architectures (GNN, CNN, RNN) are retained | Each with a redefined job | [ADR-0001](adr/0001-keep-three-architectures.md) |
| Branches are fused in parallel, never chained | Late fusion with a gate | [ADR-0001](adr/0001-keep-three-architectures.md) |
| Framework | PyTorch + PyTorch Geometric | [ADR-0002](adr/0002-pytorch-over-tensorflow.md) |
| Data source | TDC ADMET benchmark group | [ADR-0003](adr/0003-tdc-as-data-source.md) |
| VGG16 is dropped | Small CNN on fingerprints instead | [ADR-0004](adr/0004-drop-vgg16.md) |
| Feasibility is retrosynthesis, not SAscore regression | USPTO-50k seq2seq | [ADR-0005](adr/0005-feasibility-as-retrosynthesis.md) |
| None of the old code is reused | Clean rebuild | — |
