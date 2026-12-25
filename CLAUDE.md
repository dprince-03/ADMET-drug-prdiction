# CLAUDE.md — working rules for this repository

Read this before writing any code. These rules exist because the previous version of this project
failed in specific, documented ways. Every rule below maps to one of those failures.

---

## 1. The non-negotiable rule: never train a model to predict a computed quantity

The previous implementation defined its training labels like this:

```python
def calculate_admet_properties(smiles):
    mol = Chem.MolFromSmiles(smiles)
    mw   = Descriptors.ExactMolWt(mol)
    logp = Crippen.MolLogP(mol)
    hbd  = Descriptors.NumHDonors(mol)
    hba  = Descriptors.NumHAcceptors(mol)
    psa  = Descriptors.TPSA(mol)
    return [mw, logp, hbd, hba, psa]
```

All five are **deterministic functions of the input molecule**. RDKit computes them exactly, in
microseconds, from the same SMILES string the network receives. Training a network to reproduce
them, while handing it the function's own input, is learning a calculator. It produces excellent
metrics (the original reported MAE 0.2134) that mean nothing.

**Rules that follow:**

- A training label must come from a **measurement** — an assay, a clinical observation, an
  experimental readout — never from an RDKit function of the same molecule.
- `MolWt`, `MolLogP`, `TPSA`, `NumHDonors`, `NumHAcceptors`, `QED`, `SAscore`, `NumRotatableBonds`
  and every other RDKit descriptor may be used as **input features**. They must never appear as `y`.
- The same applies to the feasibility model: do not train the LSTM to predict `sascorer`. Give it
  real reaction data (USPTO-50k) and a real task (retrosynthesis).
- If you find yourself generating labels because a dataset does not have them, stop and raise it.
  That is the exact failure this rule prevents.

## 1a. No third-party model weights

Nothing downloaded that someone else trained — not MiniMol, MolE, Uni-Mol, ChemBERTa, ImageMol,
VGG16 or any ImageNet backbone. Architectures may be reimplemented; **weights may not be fetched.**

Training happens in two stages, both here:

- **stage-1** — self-supervised, on unlabelled ZINC molecules. Our code, our GPU, our checkpoint.
- **stage-2** — supervised, on the 22 labelled TDC datasets.

Use those two terms in code, configs and prose. Never write "pretrained model" unqualified — the
phrase means both "a training stage we ran" and "someone else's weights", and the ambiguity has
already caused confusion. See [ADR-0014](docs/adr/0014-no-third-party-weights.md) and
[21-STRATEGY](docs/21-STRATEGY.md).

## 2. Do not deviate from the TDC benchmark protocol

Use `tdc.benchmark_group.admet_group` splits exactly as supplied. Five seeds per benchmark. Report
mean and standard deviation. Do not substitute your own split, your own metric, or a different
train/test ratio, however reasonable it seems — the whole value of this benchmark is comparability
with published numbers, and any deviation destroys it.

## 3. Build the baseline before the neural network

XGBoost on ECFP4 + RDKit descriptors is implemented and evaluated across all 22 endpoints **before**
any neural code is written. It is the control. If it cannot roughly reproduce published results for
its model class, the data pipeline is broken and every subsequent number will be wrong in the same
way.

## 4. Report losses

If the fusion model loses to XGBoost on an endpoint, that result is reported as a loss. If a branch
contributes nothing, that is reported. Do not tune against the test set until the numbers look good.
Negative results are the project's substance, not its embarrassment.

## 5. The test set is touched once

Per seed, per endpoint, at the very end. Early stopping, model selection, ablation choice and
hyperparameter tuning all happen on a validation split carved from `train_val`.

## 6. Scalers are fitted on training data only

`StandardScaler` for descriptors and any target scaler are fitted on the train fold, then applied to
validation and test. Fitting before splitting is the most common silent leak in this field.

---

## Stack

Python lives only in `ml/`. Everything outside it is JavaScript — no TypeScript anywhere.

### ml/ (Python 3.11)

| Concern | Choice | Not |
|---|---|---|
| Framework | PyTorch 2.x | TensorFlow / Keras |
| Graphs | PyTorch Geometric | Spektral, DGL |
| Chemistry | RDKit | — |
| Data access | PyTDC | Manual downloads |
| Training loop | PyTorch Lightning | Hand-rolled loops |
| Config | Hydra + OmegaConf | argparse, edited constants |
| Tracking | MLflow (SQLite backend) | Printing to stdout |
| Tabular baseline | XGBoost | — |
| Storage | Parquet + DuckDB | PostgreSQL (training), CSV (intermediate) |
| Packaging | `pyproject.toml`, `uv` | `requirements.txt` only |
| Lint / format | `ruff` | black + flake8 + isort |
| Types | `mypy` on `src/admet/` | — |
| Tests | `pytest` | unittest |
| Inference service | FastAPI in `ml/serve/` | TorchServe, BentoML |

### backend/ and frontend/ (JavaScript)

| Concern | Choice | Not |
|---|---|---|
| Backend runtime | Node 22, ESM | CommonJS |
| Backend framework | Express 5 | — |
| Language | Plain JavaScript | TypeScript, anywhere |
| Database access | `pg` with plain SQL | Prisma, Sequelize, any ORM |
| Migrations | `node-pg-migrate` | — |
| Validation | `ajv` against `backend/openapi.yaml` | Hand-rolled checks |
| Cache / queue | `ioredis` | — |
| Frontend | Next.js App Router, JavaScript | TypeScript, CRA |
| Chemistry in JS | RDKit.js, browser-side drawing only | Computing authoritative values in JS |
| Tests | `node:test` or Vitest | — |

The backend never loads a model and never installs Python. It calls `ml/serve` over HTTP. See
[ADR-0009](docs/adr/0009-node-backend-python-inference.md).

## Code conventions

- Everything importable lives in `src/admet/`. Nothing is imported from `notebooks/`.
- Every run is driven by a Hydra config. Never hardcode a hyperparameter in a module, and never edit
  a module to change an experiment.
- Type-hint public functions. `mypy` must pass on `src/admet/`.
- No bare `except:`. No `print()` in library code — use the configured logger.
- Random seeds are set through one `seed_everything(seed)` call and recorded in the run config.
- File paths come from config, never from a module-level constant pointing at someone's home
  directory.

## Definition of done for any task

1. Code written and type-hinted
2. Unit test covering the behaviour, passing
3. `ruff check` and `mypy` clean
4. Config entry added if it introduces a tunable
5. Docs updated if it changes an interface or a documented decision

## When you are unsure

Three things warrant stopping and asking rather than guessing:

- A dataset does not have the labels the task needs
- A result looks too good (R² above ~0.95 on a biological endpoint, near-perfect classification)
- A documented decision in `docs/` appears wrong

The second one especially. On this problem, an excellent result is more likely to be a leak than a
breakthrough.
