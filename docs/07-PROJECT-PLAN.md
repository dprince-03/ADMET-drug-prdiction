# 07 — Project plan

Six phases in a straight run, plus one independent track. Each phase has a **gate**: a condition
that must hold before the next begins, so that a broken pipeline is caught in phase 1 rather than
blamed on the model in phase 4.

No calendar dates — the schedule depends on hours per week, which is still open. Effort estimates
assume prior PyTorch familiarity; add roughly 50% if PyTorch Geometric is new.

## Status, 2026-12-25

| Phase | Code | Results | Gate |
|---|---|---|---|
| 1 Data pipeline | complete | 22 endpoints cleaned, featurised, 5 seeds | **9/9 PASS** |
| 2 Baseline | complete | untuned 22/22; tuned 16/22 and running | **18/22 within 15%** |
| 3 GNN | complete | 9/22 endpoints, 5 seeds each | **on the line: 3 wins of 9** |
| 4 Other branches | complete | dnn 7/22, gnn_lstm 1/22; lstm, cnn not started | pending |
| 5 Fusion + stage-1 | code complete, untrained | corpus built; objectives verified at chance | pending |
| 6 Serving | export, service and domain verdict complete | 22 endpoints calibrated | — |
| Feasibility | complete, untrained | 49,607 reactions parsed | — |

"Code complete" means written, type-checked, unit-tested and smoke-trained — not that the
reported experiment has been run. The ablation grid needs tens of hours of wall-clock for the scratch regime
([21-STRATEGY](21-STRATEGY.md) §8), so results arrive well after the code does, and the two are
tracked separately here on purpose.

**Phase 3's gate is the live question.** It asks the GNN to beat or match the baseline on at
least a third of endpoints. At 3 of 9 it is exactly on the line, and two of those three wins sit
inside one standard deviation. Worse for the architecture: on the 7 endpoints where both have
five seeds, the plain-fingerprint `dnn` control beats the GNN **7-0** at matched parameter count.
See [23-MODEL-RESULTS](23-MODEL-RESULTS.md).

---

## Phase 1 — Data pipeline

**Deliverables**

- `admet data download` pulling all 22 TDC datasets
- Cleaning: parse, sanitise, canonicalise, InChIKey, deduplicate, scaffold, tag
- Drop log at `data/logs/drops.csv`
- Three featurisers: graph, tokens, fingerprint + descriptors
- Featurisation written to disk, once
- The three critical tests: known-molecule shapes, no scaffold across splits, masked loss zeroes

**Gate**

- Aspirin round-trips to 13 nodes, 26 directed edges, the configured token length and fingerprint shape
- No InChIKey appears in both train and test for any of the 22 datasets
- The drop log exists and the drop count per dataset is explainable

**Effort:** the largest phase. Do not rush it; everything downstream inherits its bugs.

---

## Phase 2 — Baseline

**Deliverables**

- XGBoost on ECFP4 + descriptors, all 22 endpoints, 5 seeds
- Optuna tuning against validation
- `results/baseline.parquet`
- A comparison table against the published leaderboard

**Gate**

- Baseline numbers land within a reasonable distance of published results for the same model class

**This is the phase not to skip.** If the control cannot reproduce roughly what the literature
reports, the fault is in the data pipeline, and every neural number produced afterwards will be
wrong in the same way.

---

## Phase 3 — GNN

**Deliverables**

- GINE encoder, single-task, all 22 endpoints, 5 seeds
- `results/gnn.parquet`
- Lightning module, Hydra configs, MLflow tracking in place

**Gate**

- The GNN beats or matches the baseline on at least a third of the endpoints
- A run reproduces from its config and seed

Phases 1–3 are the project's spine. Stopping here would still leave a complete, defensible piece of
work.

---

## Phase 4 — The other two branches

**Deliverables**

- BiLSTM encoder over SMILES tokens, all 22 endpoints
- CNN encoder over the fingerprint grid plus descriptor MLP, all 22 endpoints
- `results/lstm.parquet`, `results/cnn.parquet`

**Gate**

- Each branch beats chance on its own
- You can say which endpoints each branch is good at

---

## Phase 5 — Fusion and stage-1 training

The phase that carries the project's research question.

**Deliverables**

- Gated fusion over **four** paths: GNN, LSTM, image CNN, descriptor MLP
- ZINC-250k corpus prepared: graphs, SMILES, rendered images; checked against TDC test splits
- Three stage-1 objectives implemented and trained — masked atoms, next-token, contrastive images
- Stage-1 checkpoints in `ml/artifacts/stage1/`, each with a card
- SMILES augmentation in stage-2 training, test-time augmentation at inference
- Full ablation grid: **6 configurations × 2 regimes × 22 endpoints × 5 seeds = 1,320 runs**
- Gate values extracted per endpoint
- `ml/results/ablation.parquet`, `ml/results/gates.parquet`
- Error analysis on the three worst endpoints

**Gate**

- The grid is complete **in both regimes**
- Stage-1 versus from-scratch is reported per endpoint, whichever way it falls
- The gate heatmap is produced
- Losses are reported as losses, and endpoints at their data ceiling are named as such

**Cost:** two to three weeks part-time on top of the original phase 5. Most individual runs are
minutes; the grid is an overnight job, not new hardware.

**Escalation, only if stage-1 demonstrably helps:** ChEMBL's 2.4M instead of ZINC's 250k. A week of
nights rather than one.

See [21-STRATEGY](21-STRATEGY.md) and [ADR-0014](adr/0014-no-third-party-weights.md).

---

## Phase 6 — Serving (optional)

**Deliverables**

- `ml/serve/`: FastAPI inference service loading a pinned release
- `admet export` producing `ml/artifacts/releases/<version>/` with a committed model card
- `backend/`: Node 22 + Express, plain JavaScript — routes, `ajv` validation against
  `openapi.yaml`, Postgres with plain SQL, Redis cache, batch worker
- `frontend/`: Next.js, plain JavaScript — single-molecule page, batch page, RDKit.js structure
  drawing, out-of-domain banner
- `infra/`: Dockerfiles, Compose for backend + worker + inference + Postgres + Redis, Nginx,
  separate deploy scripts for frontend and backend

**Gate**

- `docker compose up` starts the backend stack; `npm run dev` in `frontend/` reaches it
  cross-origin
- A molecule scored end to end through the HTTP API, with its model version recorded in Postgres
- `backend/tests/no-python.test.js` passes

Optional for the science, not for the portfolio: this is the part someone can look at, and it
plays to an existing Node, Postgres, Redis, Docker and Nginx skillset.

---

## Independent track — Feasibility

Runs alongside phases 2–5. Shares only the tokeniser regex with the ADMET model, so it can start
any time after phase 1 and is a clean piece to hand to a separate week. Full specification in
[13-FEASIBILITY](13-FEASIBILITY.md).

**Deliverables**

- USPTO-50k ingestion, unmapped form, canonicalised, deduplicated, leakage-checked
- Shared tokeniser extended with `<bos>`, `<eos>`, `<pad>`; vocabulary from the train split only
- 3-layer BiLSTM encoder, 3-layer LSTM decoder with Luong attention, beam search width 10
- Building-block catalogue and purchasability lookup
- Three-way verdict: `feasible`, `one_step_short`, `unknown`
- `ml/results/retro.parquet`: top-1/3/5/10, invalid-SMILES rate, coverage
- The verdict and its accuracy exposed in the prediction output

**Gate**

- All four metrics measured and reported, invalid-SMILES rate included
- `test_feasibility_not_sascore.py` passes
- A top-1 above roughly 60% is treated as a leak until atom-mapping and overlap checks are rerun

If this track is not built, the project title and abstract must be narrowed to ADMET alone.

---

## Dependency map

```
  Phase 1  Data pipeline
     |
     +----> Phase 2  Baseline ----> Phase 3  GNN ----> Phase 4  LSTM, CNN ----> Phase 5  Fusion ----+
     |                                                                                              |
     +----> Feasibility track (USPTO-50k seq2seq) --------------------------------------------------+
                                                                                                    |
                                                                                                    v
                                                                                       Phase 6  Serving
```

## Write-up deliverables

Produced from `results/` by script, not assembled by hand:

| Artefact | Source |
|---|---|
| Main results table (22 endpoints × 5 configs, mean ± std) | `results/ablation.parquet` |
| Gate heatmap (22 × 3) | `results/gates.parquet` |
| Leaderboard comparison table | `results/baseline.parquet` + published values |
| Error analysis figures | `results/errors/` |
| Feasibility metrics table | `ml/results/retro.parquet` |
| Model card for the released version | `ml/artifacts/releases/<version>/model_card.json` |
| Architecture diagram | `docs/03-ARCHITECTURE.md` |
| Drop-count table | `data/logs/drops.csv` |
