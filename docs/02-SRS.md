# 02 — Software Requirements Specification

Requirements are numbered and testable. `FR` = functional, `NFR` = non-functional, `DR` = data,
`CR` = constraint. Each carries a priority: **M** must, **S** should, **C** could.

---

## 1. Data requirements

| ID | Priority | Requirement |
|---|---|---|
| DR-1 | M | The system shall retrieve all 22 datasets of the TDC ADMET benchmark group via `PyTDC`, using the official `train_val` / `test` splits without modification. |
| DR-2 | M | The system shall parse every SMILES string with RDKit, and shall exclude any molecule that fails parsing or sanitisation. |
| DR-3 | M | Every excluded molecule shall be written to a drop log recording its identifier, its SMILES and the reason for exclusion. |
| DR-4 | M | The system shall canonicalise every SMILES string before featurisation, deduplication or storage. |
| DR-5 | M | The system shall deduplicate within each dataset by InChIKey, and shall report any conflicting labels found among duplicates rather than silently selecting one. |
| DR-6 | M | The system shall verify that no InChIKey appears in both the train and test partitions of a dataset, and shall fail loudly if one does. |
| DR-7 | M | No training label shall be derived from a deterministic function of the input molecule. |
| DR-8 | M | Processed data shall be persisted as Parquet; featurised tensors shall be persisted to disk and not recomputed per epoch. |
| DR-9 | S | The system shall retrieve USPTO-50k reaction data for the feasibility model. |
| DR-10 | S | Raw downloads shall be treated as immutable; all transformation shall produce new files. |

## 2. Featurisation requirements

| ID | Priority | Requirement |
|---|---|---|
| FR-1 | M | The system shall convert a SMILES string into a molecular graph with per-atom features (atomic number, degree, formal charge, hybridisation, aromaticity, total hydrogen count, ring membership, chirality tag, mass) and per-bond features (bond type, conjugation, ring membership, stereo). |
| FR-2 | M | Bonds shall be represented as pairs of directed edges. |
| FR-3 | M | The system shall tokenise canonical SMILES with a chemistry-aware regular expression such that multi-character atom symbols (`Cl`, `Br`, `Si`) and bracketed atoms resolve to single tokens. |
| FR-4 | M | Token sequences shall be padded or truncated to a configured maximum length, with an accompanying attention mask. |
| FR-5 | M | The system shall compute ECFP4 Morgan fingerprints (radius 2, configurable bit length, default 2048) and the standard RDKit descriptor set. |
| FR-6 | M | Featurisation shall be deterministic: the same SMILES string shall always produce identical tensors. |
| FR-7 | S | The fingerprint shall be reshapeable to a 2D grid for the convolutional branch, with the shape taken from config. |

## 3. Model requirements

| ID | Priority | Requirement |
|---|---|---|
| FR-8 | M | The system shall implement a graph neural network encoder producing a fixed-length molecular embedding. |
| FR-9 | M | The system shall implement a bidirectional LSTM encoder over SMILES tokens producing a fixed-length embedding. |
| FR-10 | M | The system shall implement a convolutional encoder over the fingerprint grid, combined with a descriptor MLP, producing a fixed-length embedding. |
| FR-11 | M | The three encoders shall operate independently on the same molecule. No encoder's output shall be an input to another encoder. |
| FR-12 | M | The system shall concatenate the three embeddings and apply a learned per-branch gate before the shared trunk. |
| FR-13 | M | Gate values shall be recoverable from a trained model for inspection and reporting. |
| FR-14 | M | The system shall support one prediction head per endpoint, with the loss masked so that unlabelled heads contribute no gradient. |
| FR-15 | M | The system shall support running with any subset of the three branches enabled, selected by config. |
| FR-16 | M | The system shall implement an XGBoost baseline over fingerprints and descriptors. |
| FR-17 | S | The system shall implement a sequence-to-sequence LSTM with attention for one-step retrosynthesis on USPTO-50k, decoded by beam search. |
| FR-17a | S | Retrosynthesis training shall use the unmapped reaction form; atom-mapped input is prohibited. |
| FR-17b | S | The system shall resolve beam candidates into a three-way verdict: `feasible`, `one_step_short`, `unknown`. |
| FR-17c | S | No label in the feasibility pipeline shall originate from a computed drug-likeness function. |
| FR-18 | S | The system shall compute QED, Lipinski rule-of-five compliance and SAscore for any molecule, as reported values rather than predictions. |
| FR-19 | C | The system shall compute an applicability-domain band **per endpoint**, from the maximum Tanimoto similarity to that endpoint's own training fold, against a threshold calibrated from that fold's own similarity distribution ([ADR-0010](adr/0010-per-endpoint-applicability-domain.md)). |

## 4. Training and evaluation requirements

| ID | Priority | Requirement |
|---|---|---|
| FR-20 | M | Every run shall be fully specified by a configuration file and a random seed. |
| FR-21 | M | The system shall carve a validation split from `train_val`; the test partition shall be used only for final evaluation. |
| FR-22 | M | Early stopping and learning-rate scheduling shall monitor validation metrics only. |
| FR-23 | M | Feature scalers and target scalers shall be fitted on the training fold alone. |
| FR-24 | M | Each benchmark shall be run across 5 seeds, with results reported as mean and standard deviation. |
| FR-25 | M | The system shall apply the correct metric per dataset as specified in [04-DATA](04-DATA.md). |
| FR-26 | M | The system shall produce an ablation grid over 5 configurations × 22 endpoints × 5 seeds. |
| FR-27 | M | All runs, parameters, metrics and artefact paths shall be logged to an experiment tracker. |
| FR-28 | S | The system shall export per-endpoint gate weights to a results table. |
| FR-29 | C | The system shall produce atom-level attributions for the GNN branch on request. |

## 5. Interface requirements

| ID | Priority | Requirement |
|---|---|---|
| FR-30 | M | The system shall expose a command-line interface covering download, prepare, train, evaluate and predict. |
| FR-31 | M | `predict` shall accept a single SMILES string or a file of SMILES strings and emit predictions for all endpoints. |
| FR-32 | S | Prediction output shall include the feasibility flag, the drug-likeness values and the applicability-domain flag alongside the ADMET numbers. |
| FR-33 | C | The backend (Node + Express) shall expose an HTTP API for prediction, and shall obtain predictions from the Python inference service over the internal network. |
| FR-34 | C | The frontend (Next.js, plain JavaScript) shall provide a page accepting a SMILES string and rendering the full profile, and shall be deployable independently of the backend. |
| FR-35 | C | Every backend request and response shall be validated at runtime against `backend/openapi.yaml`. |
| FR-36 | M | The system shall export a versioned model release containing checkpoints, fitted scalers, vocabulary and a model card. |
| FR-37 | M | The inference service shall load one pinned model version at startup, never per request. |
| FR-38 | M | Every stored prediction shall reference the model version that produced it. |
| FR-39 | C | The backend shall expose a name-resolution endpoint turning a compound or brand name into candidate structures, trying OPSIN before PubChem, caching by normalised query, and returning every match with its source and confidence rather than auto-selecting one ([16-BACKEND](16-BACKEND.md) §2). |
| FR-40 | C | A structure obtained by name resolution shall never be predicted without an explicit user confirmation of that structure. Resolution and prediction shall remain separate requests. |

## 6. Non-functional requirements

| ID | Priority | Requirement |
|---|---|---|
| NFR-1 | M | **Scoped 2026-12-28.** A run of a configuration that does not perform message passing at training time shall reproduce **bit-identically** given the same config, seed and environment. Measured: `dnn`, `minimol` at delta `0.000000`. |
| NFR-1a | M | A run of a configuration that trains a graph shall have its run-to-run variation **measured and reported**. Bit-exactness is not achievable — PyG scatter-add has no deterministic kernel and `warn_only=True` proceeds rather than raising. Observed: `gnn` 0.0220, `fusion_all` 0.0365 roc-auc on `dili`. See [09-EXPERIMENT-PROTOCOL](09-EXPERIMENT-PROTOCOL.md) R-1 and R-7. |
| NFR-2 | M | No single training run shall require more than 4 GB of GPU memory, of the 6 GB available on the local RTX 3060 Laptop. The 4 GB figure is a deliberate ceiling, not the hardware limit: it leaves headroom for a second process and for thermal headroom on a laptop chassis. Where a model cannot fit, gradient accumulation shall be used rather than raising the requirement. |
| NFR-3 | M | Full featurisation of the ADMET benchmark group shall complete in under 30 minutes on 2 CPU cores. |
| NFR-4 | M | Training one endpoint with the full fusion model shall complete in under 30 minutes on the local RTX 3060 Laptop. |
| NFR-5 | M | `ruff` and `mypy` shall pass on `src/admet/` with no errors. |
| NFR-6 | M | The test suite shall pass before any phase gate is considered met. |
| NFR-7 | S | The ADMET profile for a single molecule shall complete in under 500 ms on CPU, excluding model load and excluding feasibility. Twenty-two single-task forward passes cost 150–400 ms on their own ([16-BACKEND](16-BACKEND.md) §3), so the earlier 200 ms figure — written before any model existed — was unreachable by the architecture ADR-0007 chose. If phase 5's multi-task model performs comparably, the release should prefer it: 22 passes collapse to one, and 200 ms comes back within reach. Confirm by benchmark in phase 6; a miss is a finding, not a gate failure. |
| NFR-8 | S | The repository shall install from `pyproject.toml` with a single command on Linux and macOS. |
| NFR-9 | C | A containerised build shall start the serving stack with one `docker compose up`. |

## 7. Constraints

| ID | Requirement |
|---|---|
| CR-1 | Python 3.11. |
| CR-2 | PyTorch and PyTorch Geometric. TensorFlow shall not be a dependency. |
| CR-3 | Only openly available datasets. No licensed or proprietary data. |
| CR-4 | No dataset shall be redistributed in the repository; data directories are gitignored. |
| CR-5 | Model outputs shall carry a research-use disclaimer and shall not be presented as clinical guidance. |
| CR-6 | From phase 6 the repository has six top-level directories: `ml/`, `backend/`, `frontend/`, `infra/`, `data/`, `docs/`. |
| CR-7 | Python shall appear only under `ml/`. The backend shall contain no Python dependency and no model runtime. |
| CR-8 | No TypeScript shall be used in any component. |
| CR-9 | Model weights shall not be committed to version control; model cards shall be. |

## 8. Acceptance tests

| ID | Test | Verifies |
|---|---|---|
| AT-1 | Aspirin featurises to a graph of 13 nodes and 26 directed edges, a token sequence of the configured length, and a fingerprint of the configured shape | FR-1, FR-2, FR-5 |
| AT-2 | No InChIKey appears in both train and test for any of the 22 datasets | DR-6 |
| AT-3 | A batch containing rows labelled for only one endpoint produces zero gradient on every other head | FR-14 |
| AT-4 | Two runs of the same config and seed produce identical metrics | NFR-1 |
| AT-5 | A scaler fitted inside the training loop has not seen validation or test rows | FR-23 |
| AT-6 | No module computes `y` from an RDKit descriptor function | DR-7 |
| AT-7 | Disabling a branch by config changes the parameter count and leaves the run otherwise valid | FR-15 |
| AT-8 | The backend dependency tree contains no Python and no model runtime | CR-7 |
| AT-9 | Every backend response validates against its own schema in `openapi.yaml` | FR-35 |
| AT-10 | A feasibility label never originates from `admet.chem.druglikeness` | FR-17c |
| AT-11 | A released model loads from its card alone and reproduces the card's reported metrics | FR-36, SC-10 |
| AT-12 | `/v1/predict` rejects a bare name; no code path reaches the model from a resolved name without a confirmed structure | FR-40 |
