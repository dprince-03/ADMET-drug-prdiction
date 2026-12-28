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

## 1a. The GNN branch is MiniMol; guard the test splits instead

The earlier rule here forbade third-party model weights. **That rule is withdrawn** — reversed by
the project owner on 2026-12-25, after the constraint was built, measured and found not to pay.
See the reversal note at the top of [ADR-0014](docs/adr/0014-no-third-party-weights.md).

The GNN branch uses **MiniMol**, a published GINE-based foundation model: ~10M parameters,
pretrained on ~6M molecules and ~500M labels across ~3,300 tasks.

**Licence position, checked before adoption.** The code is MIT (Graphcore Ltd, 2024) and the
weights ship inside that MIT-licensed wheel, with `License-File: LICENSE` applying it to the whole
distribution. But no document anywhere uses the word *weights* — the README says "the included
code". Treating them as MIT is a reasonable reading, not an explicit grant. Ship the MIT notice
with any artefact containing them, cite arXiv:2404.14986, and get written confirmation before
publishing or commercialising — **including about the training data**, which is CC BY-NC-SA 4.0
(non-commercial) one step upstream of the MIT weights.

Two things survive from the withdrawn rule and still bind:

- **Terminology.** Say **stage-1** (pretraining, whoever did it) and **stage-2** (fine-tuning on
  the 22 labelled datasets). Never "pretrained model" unqualified — it means both a training
  stage and a downloaded artefact, and the ambiguity has already cost time here.
- **Attribution.** Any result obtained with MiniMol is **labelled as such in every table**. The
  from-scratch and self-supervised runs stay in the results as configurations; they are what
  quantifies the return on pretraining scale.

## 1b. Never contaminate the test splits

The 22 TDC benchmark test splits are the scoreboard. Auxiliary training data now comes from
Polaris, PharmaBench, the wider TDC ADMET collection and the bioassay sets, all curated from
overlapping literature — so they **will** contain test molecules unless filtered.

Before any auxiliary source enters training: canonicalise, compute InChIKeys, drop every row whose
key appears in any of the 22 test splits, log the count to `data/logs/contamination.csv`, and
assert the intersection is empty. A pipeline that fails this **halts**; it does not warn.
Near-duplicate screening at 0.95 Tanimoto is a second pass. See [04-DATA](docs/04-DATA.md) §3.

**Filter on connectivity, not only on the exact key.** Measured 2026-12-25: 69.1% of the 22 test
splits appears by exact InChIKey in the LargeMix corpora as published, and a further 4.2% appears
only as a different stereoisomer, salt form or tautomer. An exact-key filter leaves that 4.2%
behind. The three `cyp*_veith` endpoints sit at ~97% because they and PCBA_1328 are both PubChem
BioAssay — the same assays entering the project as benchmark and as corpus. See
[23-MODEL-RESULTS](docs/23-MODEL-RESULTS.md) for what that does and does not imply about MiniMol,
whose authors did screen the test splits.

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

## 7. New code ships with a test that RUNS it, not one that imports it

Six things in this repository existed without ever having executed:

| what | how it presented | found by |
|---|---|---|
| the CV folds | `--cv-folds K` featurised K folds per seed; nothing read them | writing the loop that consumes them |
| `select_epoch` | defined, documented, called from nowhere | grepping for its callers |
| `eval/report.py` | imported fine; the comparison table had never regenerated | a stale file timestamp |
| the gate heatmap | rendered; plotted six statistics per branch as six extra branches | trying to render it |
| `eval ablation` | exited 0 and printed a hardcoded block of shell | rewriting it |
| the `__main__` guard | `python -m admet.cli <anything>` exited 0 having done nothing | a table that had not changed |

Every one passed `ruff`, passed `mypy`, and was covered by tests that imported the module and
checked a return value. **Import-and-assert proves a function is correct in isolation; it says
nothing about whether anything calls it.** Coverage caught some of these and would not have caught
the CV folds or `select_epoch`, both of which were exercised by unit tests while being dead in the
pipeline.

So: a unit test is necessary and is not sufficient. Any new capability also gets a test that
drives it the way the system will — through the CLI, the training loop, or the pipeline stage that
is supposed to invoke it — and asserts the artefact it is supposed to produce exists and is
non-empty. Three concrete forms this takes:

- **A CLI command** gets a smoke test: `--help` exits 0, impossible input exits non-zero, and a
  cheap success path leaves a real file behind (`tests/test_cli_smoke.py`).
- **A run artefact** is asserted after the run, not assumed from an exit status
  (`training/artefacts.py`). A zero-byte file counts as missing, because matplotlib and pandas
  both create the file before writing it.
- **A behavioural claim in `docs/`** names the test that proves it, in backticks, and
  `ml/scripts/check_doc_claims.py` fails in CI if that name does not resolve. Three documents in
  two days asserted behaviour the code did not have.

The question to ask of any new code is not "is it tested?" but **"what would fail if I deleted the
body of this function?"** If the answer is "nothing, for a while", it is not wired in.

## 7a. A script with no injectable paths is a script whose logic is untested

Its bugs do not announce themselves; they present as *nothing happening*. Twice now:

| what | the bug | how it presented |
|---|---|---|
| `eval ablation` | hardcoded paths, no `--results`, no `--dry-run` | exited 0 and printed a block of shell |
| `run_grid.sh --wait-for` | waited for `22/22`, a **success-only** trigger | a wave that ended at 20/22 meant the queued wave never started, the 48-hour deadline expired, and nothing on disk said so |
| `run_grid.sh` gate health | the guard runs only under `--probe-endpoint`, which defaults to empty | the systemd unit omitted it, so 30 runs across 6 endpoints went unchecked — and 5 of the 6 would have failed the 33% halt threshold |

Both passed review. Both were unreachable by any test, because every path they touched was a
literal — a results directory, a log file, a completion condition — so there was no way to drive
them except to run the real thing for ten hours and see.

This is the same disease as §7 and it has a specific cure, because orchestration scripts cannot be
unit-tested in the ordinary way:

- **Any script that gates, queues, or decides gets a `--check-only` mode.** It evaluates its
  condition once, prints the verdict and the evidence, and exits without doing the work. Distinct
  exit codes for the distinct answers, not just 0 and 1.
- **Every path it reads or writes is an argument**, defaulting to the production value. A test
  that cannot point the script at a fixture directory is a test that cannot run.
- **A test drives it as a subprocess**, over fixture files, asserting each branch — including the
  branch where the upstream thing *failed* rather than succeeded
  (`tests/test_grid_terminal_trigger.py`).

Until all three exist, the script is not done, whatever it does when run by hand.

**And a halt condition that is opt-in is not a halt condition.** The third row above is the
invocation one level up having no test: the guard was correct, tested, and wired to a flag nobody
passed. Anything that can stop the run defaults to **on**, and the thing that launches it is
covered by a test asserting the guard actually ran — the artefact being a fresh entry in its log,
per §7b.

## 7b. A process terminating is not evidence that work happened

Three occurrences, and the third was found only because a progress file happened to be watched:

| what | reported | actually did |
|---|---|---|
| `python -m admet.cli <anything>` | exit 0 | nothing; there was no `__main__` guard |
| `eval applicability` | exit 0, file written | wrote `{}` — two bytes, zero thresholds, and the service believed it had them |
| `run_grid.sh` | `CONFIG DONE`, then `GRID COMPLETE` | 16 consecutive `rc=127`s — `uv` was not on the PATH, so **not one endpoint ran** |

The third is the worst because the sentinel it wrote is load-bearing: a downstream wave triggers on
`GRID COMPLETE`, so a sweep that ran nothing would have released a wave over zero results.

**The rule.** Anything that reports completion verifies the *artefact* it was supposed to produce —
that it exists, and that it is non-trivial. Not that the call returned. Not that the exit status
was 0. Concretely:

- **A zero-byte file counts as missing**, and so does a structurally empty one: `{}`, a parquet
  with no rows, a figure of 0 bytes. matplotlib and pandas both create the file before writing it.
  `training/artefacts.py` exists for this and is the place to add to.
- **`|| true` is banned on anything load-bearing.** It converts a broken command into a silent
  one. Report the failure, then decide whether to continue — the decision is fine, the silence is
  not.
- **A completion sentinel is written only after the artefact is verified**, never before and never
  unconditionally. If the verification fails, the sentinel is *not* written and the exit status is
  non-zero, so whatever waits on it keeps waiting rather than proceeding over nothing.
- **"All of N failed" is a distinct outcome from "N finished."** A batch whose every item errored
  has not completed; it has failed in a way that usually means the environment is wrong, and
  repeating it for the remaining configurations only repeats the fault.

The question to ask of any runner is: **if the thing it calls were deleted, would this still print
success?** For all three above, the answer was yes.

**The clearest statement of the rule is the fourth occurrence, which happened while enforcing it.**
Minutes after this section was written, the doc gate was run as
`check_doc_claims.py ... 2>&1 | tail -3` and reported clean. It was not clean: a test had just been
renamed, the gate had caught the dangling citation and exited 1, and `tail -3` had scrolled the
failure off the top. The output *looked* fine, so the gate was recorded as passing.

Checking that output looks right is not checking that a gate passed. **Read the exit status.** A
pipeline's status is its last command's, so `cmd | tail` reports `tail`'s success and discards
`cmd`'s — use `${PIPESTATUS[0]}`, `set -o pipefail`, or redirect to a file and check `$?` before
reading it. The same mistake sits one level up from the three above, and it is the one most likely
to recur, because it feels like verification while being the opposite: the three above were runners
trusting an exit code they never read, and this was a reader trusting output it never checked the
code for.

## 7c. A rule is most likely to be broken in the act of enforcing it

Three instances now, all on 2026-12-27, each within minutes of the rule being written:

| the rule | how it was broken, while enforcing it |
|---|---|
| §7b — verify the artefact, not the exit status | the doc gate was checked with `\| tail -3`, so its **exit 1 was never read**. Output looked clean; the gate had failed. |
| §7 — a checker needs a test that would fail if its body were deleted | `gate_health()`, written *to enforce* the gate-health caveat, read a `spread` key the cell does not have, took the `0.0` default, and returned **FAIL on all 20 cells for every endpoint** — including the one the guard passes. Stuck on FAIL looks conservative and silently withholds everything. |
| §7a — every path an argument, or the logic is untestable | the test *for the new §7a fix* needed the `rc=0` branch; `LOGS` was still a literal, so the fixture log landed in the **real** `artifacts/runs/logs`, and the helper had a fallback that read it back from production and called it a pass. |

**Why this keeps happening is structural, not careless.** Writing a rule down produces a feeling of
having dealt with the problem, and the very next action — building the thing that enforces it — is
taken in that feeling. Enforcement code is also the code least likely to be tested against a
*wrong* answer, because a checker that says FAIL and a checker that is stuck on FAIL look identical
from outside, and so do a gate that passed and a gate whose failure was never read.

So, concretely:

- **A new checker is tested against a case it must PASS**, not only one it must fail. The
  stuck-on-FAIL bug survives any number of must-fail tests. Where a second implementation of the
  same criteria already exists, **cross-check the numbers against it** rather than against a
  hand-written expectation — that is what caught `gate_health()`.
- **A test for a gating script must fail when pointed at an empty fixture tree.** If it still
  passes, it is reading production. Never give such a test a fallback path; a missing artefact is
  the result, not a reason to look elsewhere.
- **Re-read the rule you have just written before shipping the thing that enforces it.** All three
  of these were caught by that question and none by review.

**And a trigger waits for a terminal state, never for success.** "All 22 present" is not the
condition; "all 22 present, or the upstream job has stopped" is. Anything downstream of a
success-only condition silently never runs on the day the upstream job fails — which is the day it
mattered. When the terminal state is reached short, the missing work is **written to a file**, not
to a terminal buffer that dies with the session.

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
3. **A test that runs it the way the system will**, asserting the artefact it produces exists and
   is non-empty — see §7. A passing unit test does not establish that anything calls it.
3a. If it gates, queues or decides: a `--check-only` mode, every path an argument, and a
   subprocess test covering the upstream-failed branch — see §7a.
3b. If it reports completion: the artefact is verified to exist and be non-trivial before the
   sentinel is written, and "all of N failed" is distinguished from "N finished" — see §7b.
3c. If it enforces a rule: a test for the case it must **pass**, cross-checked against any second
   implementation, and its test fails when pointed at an empty tree — see §7c.
4. `ruff check` and `mypy` clean
5. Config entry added if it introduces a tunable
6. Docs updated if it changes an interface or a documented decision, with each behavioural claim
   naming the test that proves it

## When you are unsure

Three things warrant stopping and asking rather than guessing:

- A dataset does not have the labels the task needs
- A result looks too good (R² above ~0.95 on a biological endpoint, near-perfect classification)
- A documented decision in `docs/` appears wrong

The second one especially. On this problem, an excellent result is more likely to be a leak than a
breakthrough.

### The too-good rule points at reference values too

It applies to **other people's numbers as readily as to ours**. A published figure is a
measurement someone else made, with the same ways of going wrong, plus transcription and a
website in between. Check it against its source paper before treating a gap as yours.

Two things make this concrete, both learned on 2026-12-25:

- **A hypothesis that explains an artefact is the most dangerous kind.** Our
  `bioavailability_ma` score was 0.264 below a "published" figure. A real, visible weakness in
  our pipeline — a 64-molecule validation fold at 77% positive, selected epochs ranging 1 to 14 —
  was available to explain it, and was written up as the leading diagnosis. The explanation was
  sound. The thing it explained did not exist: the reference value came from a TDC page serving a
  different dataset's leaderboard, and MiniMol's own paper reports 0.699, which we were within
  0.021 of. Having a good explanation for a discrepancy is not evidence the discrepancy is real.
  Establish that it is real first.
- **Models do not fail in unison; reference values do.** Three independent model classes
  (gradient-boosted trees on fingerprints, an MLP on the same, and a foundation model's
  embeddings) agreed within 0.03 of each other and all sat below every one of twenty published
  entries. That convergence was reported as evidence the gap was genuine. It was the opposite:
  the one thing all three had in common was what they were being compared against.

When our number disagrees with a published one by more than the spread between our own model
classes, audit the published number before diagnosing ours.
