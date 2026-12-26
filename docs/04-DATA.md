# 04 — Data

## 1. Source

**Therapeutics Data Commons (TDC), ADMET benchmark group.** Installed via `pip install PyTDC`.
Official splits ship with the package. Nothing is scraped, nothing is licensed.

<https://tdcommons.ai/benchmark/admet_group/overview/>

```python
from tdc.benchmark_group import admet_group

group = admet_group(path="data/raw/")
benchmark = group.get("Caco2_Wang")
train_val, test = benchmark["train_val"], benchmark["test"]
```

Evaluation goes through TDC's own evaluator so that metrics match the leaderboard definition:

```python
predictions = {"Caco2_Wang": y_pred}
group.evaluate(predictions)
```

## 2. Row schema

Every one of the 22 datasets has the same three columns.

| Column | Type | Meaning |
|---|---|---|
| `Drug_ID` | string | Compound name or identifier |
| `Drug` | string | SMILES representation of the molecule |
| `Y` | float or int | The label: a measured value for regression, 0/1 for classification |

```csv
Drug_ID,Drug,Y
estradiol,C[C@]12CC[C@H]3[C@@H](CCc4cc(O)ccc34)[C@@H]1CC[C@@H]2O,-4.52
```

That is the entire input. No 3D coordinates, no assay metadata, no protein targets.

## 3. The 22 endpoints

Sizes and metrics as published on the TDC overview page, retrieved 23 December 2026.

> **These are unique-compound counts, not row counts.** Measured against the actual split files on
> 2026-12-24, 13 of the 22 match the row count exactly; the remaining 9 contain more rows than
> this table lists, and match it exactly once duplicate SMILES are collapsed. `PPBR_AZ` is the
> extreme case: 2,790 rows, 1,797 unique compounds. So a dataset whose file is "too big" is not
> evidence of a corrupt download — the duplicates are in TDC's own distribution, and `clean.py`
> removes them by InChIKey (`configs/clean/default.yaml`, `deduplicate: true`). Expect roughly
> 1,200 deduplication drops in total across those 9 datasets, recorded in the drop log.
>
> This matters when re-verifying the table at the phase-2 gate ([12-RISKS](12-RISKS.md) R-9):
> compare against unique compounds, or 9 of 22 will look wrong when they are not.

| # | Dataset | ADMET stage | Task | Compounds | Metric |
|---|---|---|---|---|---|
| 1 | Caco2_Wang | Absorption | Regression | 906 | MAE |
| 2 | HIA_Hou | Absorption | Binary | 578 | AUROC |
| 3 | Pgp_Broccatelli | Absorption | Binary | 1,212 | AUROC |
| 4 | Bioavailability_Ma | Absorption | Binary | 640 | AUROC |
| 5 | Lipophilicity_AstraZeneca | Absorption | Regression | 4,200 | MAE |
| 6 | Solubility_AqSolDB | Absorption | Regression | 9,982 | MAE |
| 7 | BBB_Martins | Distribution | Binary | 1,975 | AUROC |
| 8 | PPBR_AZ | Distribution | Regression | 1,797 | MAE |
| 9 | VDss_Lombardo | Distribution | Regression | 1,130 | Spearman |
| 10 | CYP2C9_Veith | Metabolism | Binary | 12,092 | AUPRC |
| 11 | CYP2D6_Veith | Metabolism | Binary | 13,130 | AUPRC |
| 12 | CYP3A4_Veith | Metabolism | Binary | 12,328 | AUPRC |
| 13 | CYP2C9_Substrate_CarbonMangels | Metabolism | Binary | 666 | AUPRC |
| 14 | CYP2D6_Substrate_CarbonMangels | Metabolism | Binary | 664 | AUPRC |
| 15 | CYP3A4_Substrate_CarbonMangels | Metabolism | Binary | 667 | AUROC |
| 16 | Half_Life_Obach | Excretion | Regression | 667 | Spearman |
| 17 | Clearance_Hepatocyte_AZ | Excretion | Regression | 1,020 | Spearman |
| 18 | Clearance_Microsome_AZ | Excretion | Regression | 1,102 | Spearman |
| 19 | LD50_Zhu | Toxicity | Regression | 7,385 | MAE |
| 20 | hERG | Toxicity | Binary | 648 | AUROC |
| 21 | AMES | Toxicity | Binary | 7,255 | AUROC |
| 22 | DILI | Toxicity | Binary | 475 | AUROC |

**9 regression, 13 classification.** Fifteen datasets have fewer than 2,000 compounds. This is the
defining property of the problem: it is a small-data problem wearing deep-learning clothes, and it
is why a gradient-boosted tree is a serious competitor.

### What the endpoints mean

- **Caco2** — permeability across an intestinal cell monolayer; a proxy for oral absorption.
- **HIA** — human intestinal absorption, measured as absorbed or not.
- **Pgp** — whether the molecule is a P-glycoprotein substrate; that pump ejects drugs from cells.
- **Bioavailability** — the fraction reaching systemic circulation after an oral dose.
- **Lipophilicity** — measured logD at pH 7.4. Measured, not the computed LogP.
- **Solubility** — aqueous solubility from AqSolDB.
- **BBB** — blood–brain barrier penetration.
- **PPBR** — plasma protein binding rate; bound drug is inactive.
- **VDss** — volume of distribution at steady state; how widely the drug spreads into tissue.
- **CYP ... _Veith** — inhibition of a cytochrome P450 enzyme; the main source of drug–drug
  interactions.
- **CYP ... _Substrate** — whether the enzyme metabolises the molecule.
- **Half_Life** — elimination half-life in humans.
- **Clearance** — rate of removal, measured in hepatocytes and in liver microsomes.
- **LD50** — acute toxicity, the dose lethal to 50% of a test population.
- **hERG** — blockade of the hERG cardiac potassium channel; a cause of fatal arrhythmia and a
  common reason drugs are withdrawn.
- **AMES** — mutagenicity in the Ames bacterial assay.
- **DILI** — drug-induced liver injury.

## 4. Feasibility data

| Source | Size | Use | Access |
|---|---|---|---|
| USPTO-50k | ~50,000 reactions | One-step retrosynthesis: product in, reactants out | Open, widely mirrored; standard splits published |
| USPTO-MIT / USPTO-full | ~480,000 reactions | Same task at larger scale if needed | Open |

Row format: reaction SMILES, `reactants>>product`, with an atom-mapped variant available. Use the
canonical unmapped form for the sequence model.

## 5. Stage-1 corpus (required)

Unlabelled molecules for self-supervised **stage-1** training of our own networks
([21-STRATEGY](21-STRATEGY.md)). No labels, so no leakage risk and no licence complications — but
check for overlap with the TDC test splits by InChIKey anyway, and exclude matches.

| Source | Size | Role |
|---|---|---|
| **ZINC-250k** | 250,000 | Primary stage-1 corpus. Drug-like, purchasable, standard choice. |
| ChEMBL | ~2.4M | Escalation, **only** after ZINC-250k has shown stage-1 helps |

Stored at `data/zinc/`, gitignored. Used three ways: as graphs for the GNN, as SMILES for the LSTM,
and as RDKit-rendered images for the CNN.

**No labels are taken from these sources.** They supply structures only. Adding labelled data from
PubChem BioAssay would mix assay protocols, break comparability with the leaderboard, and risk
contaminating the TDC test splits — see §9.

Promoted from optional to required by [ADR-0014](adr/0014-no-third-party-weights.md): with no
third-party weights available, stage-1 was the only route to a network that knows any chemistry.
**Superseded 2026-12-25:** the constraint was withdrawn and the GNN branch is MiniMol, so ZINC
drops back to optional — retained because the scratch-versus-stage-1 comparison already run on
three endpoints stays in the results table as a reference point. See
[ADR-0014](adr/0014-no-third-party-weights.md)
before it sees 475 labelled molecules.

## 6. Cleaning pipeline

Executed once, in this order, producing `data/processed/<dataset>.parquet`.

1. **Parse.** `Chem.MolFromSmiles(smiles)`. Failures are dropped and logged.
2. **Sanitise.** `Chem.SanitizeMol`. Failures dropped and logged.
3. **Canonicalise.** `Chem.MolToSmiles(mol)` — the canonical form is what is stored and tokenised.
4. **InChIKey.** Computed for every molecule; used for deduplication and leakage checks.
5. **Deduplicate.** Within a dataset, by InChIKey. Conflicting labels among duplicates are reported,
   not silently resolved.
6. **Scaffold.** Bemis–Murcko scaffold computed and stored, for split verification and analysis.
7. **Tag.** Each row tagged with its official TDC split (`train_val` or `test`).
8. **Cross-split duplicates.** Standardisation can map two rows TDC supplied as distinct molecules
   onto one compound — a tautomer, a protonation variant, or a parent alongside its salt. The
   training-side copy is removed and logged; the test row is never touched. 30 molecules across 7
   endpoints, with the full evidence and reasoning in
   [ADR-0012](adr/0012-cross-split-duplicates.md).
9. **Leakage check.** Assert no InChIKey appears in both partitions. Fail the pipeline if one does.
   This runs *after* step 8, so the guarantee holds regardless of that step's policy.

Expect roughly 1–2% of rows to be dropped across public ADMET sets. The drop count per dataset is
reported in the write-up; the gap between the published size and the trained size must be
explainable.

### What the first full run actually did

Measured 2026-12-25 across all 22 endpoints: **873 drops in total** across 17 of them, reconciling
exactly (`raw == cleaned + dropped + merged` for every endpoint, asserted by the pipeline).

| Reason | Count | What these are |
|---|---|---|
| `no_organic_fragment` | 351 | Inorganic compounds — no carbon at all |
| `duplicate_label_conflict` | 221 | Regression replicates disagreeing by more than `conflict_tolerance` σ |
| `disallowed_element` | 165 | Organometallics — Al, Hg, Zn, Co, Sn |
| `duplicate_label_tie` | 66 | Binary replicates split evenly; a tie says nothing about which label is right |
| `too_few_heavy_atoms` | 38 | Single atoms and tiny fragments |
| `cross_split_duplicate_removed_from_train` | 30 | See [ADR-0012](adr/0012-cross-split-duplicates.md) |
| `too_many_heavy_atoms` | 2 | Polymers and peptide chains |

Binary and regression endpoints resolve duplicates differently — majority with ties dropped, versus
median within a spread tolerance — so the two reasons above are not interchangeable. The endpoint
configs spell the task `binary`, not `classification`; `admet.tasks.is_classification` is the single
place that mapping lives, and it raises on an unrecognised string rather than defaulting to
regression.

Two things are worth stating plainly rather than leaving for someone to rediscover:

**`solubility_aqsoldb` drops 4.9%, well above the 1–2% expected above.** This is a property of that
dataset, not a pipeline fault: AqSolDB is a *general* aqueous-solubility database, not a drug set,
so it carries inorganic salts and organometallics (325 and 38 of its drops respectively). Those
compounds are genuinely outside the applicability domain of every featuriser here. The consequence
is that this endpoint's model is trained on the organic subset and must be described that way.

**Deduplication is by InChIKey, so it is stricter than deduplication by SMILES.** The unique-SMILES
counts in §3 are therefore an upper bound on the trained size: `caco2_wang` has 906 unique SMILES
but 892 unique InChIKeys, because salt-stripping maps several salts onto one parent. Reconciling a
trained size against §3 must account for this.

A molecule that survives cleaning but whose label is merged with another's is **not** a drop. The
pipeline reports merges separately and `n_replicates` records how many raw rows each surviving row
represents, so the arithmetic closes without conflating the two.

## 7. Splits

Use TDC's official splits exactly. They are **scaffold-based**, not random.

A random split inflates every metric on chemical data, because close analogues of test molecules sit
in the training set and the model recognises the scaffold rather than learning chemistry. If a split
is ever constructed locally — for a dataset outside the benchmark group — it must be a Bemis–Murcko
scaffold split.

Validation is carved from `train_val`, not from `test`:

```
train_val  --(scaffold split, per seed)-->  train (80%) + validation (20%)
test       --(untouched until final evaluation)-->
```

## 8. Storage layout

| Path | Format | Contents | In git |
|---|---|---|---|
| `data/raw/` | CSV | TDC downloads, immutable | No |
| `data/processed/` | Parquet | Cleaned, canonical, deduped, tagged | No |
| `data/featurised/` | `.pt`, `.npy`, `.json` | Graphs, token ids, fingerprints, descriptors | No |
| `data/logs/drops.csv` | CSV | Every excluded row and why | Yes |
| `results/` | Parquet | Metrics, gates, ablation grid | Yes |

### The featurised layer is split in two

```
data/featurised/<dataset>/
├─ graphs.pt                  # list of {x, edge_index, edge_attr, smiles}
├─ fingerprints.npy           # [n, 1, 32, 64] uint8
├─ descriptors_raw.npy        # [n, 210] float64, UNSCALED
├─ descriptor_names.json
└─ seed<k>/
   ├─ fold_index.json         # row positions for train / val / test
   ├─ vocab.json              # built from the TRAIN FOLD only
   ├─ token_ids.npy           # [n, max_len] int64
   ├─ token_mask.npy          # [n, max_len] int64
   ├─ descriptors.npy         # [n, kept] float32, scaled
   ├─ descriptor_keep.npy     # which columns survived selection
   └─ descriptor_scaler.joblib
```

The division is not a storage optimisation, it is a leak boundary. Everything in the top level is a
**pure function of the molecule**, so it is identical for every seed and written once. Everything
under `seed<k>/` is **fitted on the train fold** — the vocabulary and the descriptor scaler both —
and the train/validation carve-out varies by seed ([CLAUDE.md](../CLAUDE.md) §6). Sharing the second
group across seeds would leak one fold's statistics into another's.

The fold directories hold *indices*, not copies, so there is exactly one copy of each graph on disk
however many seeds are prepared.

Query the processed layer with DuckDB — no server, no import step:

```sql
SELECT dataset, count(*), avg(Y) FROM 'data/processed/*.parquet' GROUP BY 1;
```

## 9. Rules

- **No label may be a computed function of the molecule.** See [CLAUDE.md](../CLAUDE.md) §1.
- **No labels from outside TDC.** Unlabelled structures only, and checked against the test splits by
  InChIKey before use (§5).
- **No label may be a computed function of the molecule.** See CLAUDE.md section 1.
- **The 22 benchmark test splits are sacred.** Nothing from any auxiliary source may touch them.
  Every auxiliary source is InChIKey-filtered before use, the count logged to
  `data/logs/contamination.csv`, and the empty intersection asserted. The pipeline halts on a
  violation; it does not warn.
- ~~No third-party model weights.~~ **Withdrawn 2026-12-25** — the GNN branch is MiniMol. The
  MIT notice ships with any artefact containing its weights, and every table says which rows
  used it. See [ADR-0014](adr/0014-no-third-party-weights.md).
  See [CLAUDE.md](../CLAUDE.md) §1a and [ADR-0014](adr/0014-no-third-party-weights.md).
- Raw downloads are immutable; every transformation writes new files.
- No dataset is committed to the repository.
- Featurisation happens once, to disk. Never inside a dataloader.
- Canonicalisation happens before tokenisation, deduplication and storage, always.

## Cross-validated model selection on small endpoints

**Added 2026-12-26, as hygiene rather than as a fix for anything.** The 64-molecule validation
carve on `bioavailability_ma` was once written up as the leading explanation for a reproduction
failure. That failure did not exist — the reference value was another benchmark's, see
[23-MODEL-RESULTS](23-MODEL-RESULTS.md). The weak selection signal is real all the same, and is
worth removing on its own merits; it is simply not evidence of anything.

Measured on `bioavailability_ma` (511 `train_val` rows, 77% positive, 364 scaffold groups):

| | train | validation | negatives informing selection |
|---|---:|---:|---:|
| single carve (what reported scores use) | 447 | 64 | **18** |
| 5-fold scaffold CV (selection only) | ~409 | ~102 each | **116** |

Across five seeds the single carve gave validation AUROCs of 0.589, 0.709, 0.751, 0.776, 0.862 and
selected epochs of 1, 6, 7, 13, 14. That is selection driven by noise.

`admet data prepare --cv-folds 5` writes, per seed, K scaffold-disjoint folds under
`seed{N}/cv{K}_fold{i}/`. Three properties make this safe:

- **Each fold is a complete fold.** Its own descriptor scaler, keep-mask and token vocabulary,
  each fitted on that fold's train side alone. Sharing the seed-level scaler across folds would
  fit it on rows that then serve as validation — the silent leak §6 of CLAUDE.md exists to
  prevent. Verified: the five folds' scaler means are 2.75074, 2.69540, 2.69436, 2.70851, 2.68954,
  all distinct from each other and from the reported fold's 2.75168.
- **Separate directories.** A CV fold's scaler is fitted on less data, so loading one in place of
  the reported fold would quietly change what a number means. `fold_dir_name` keeps them apart and
  `load_fold` will not silently substitute one for the other.
- **It selects, it does not score.** The K fold models choose a stopping epoch —
  `splits.select_epoch` takes the **median**, not the mean, because one fold routinely stops at
  epoch 1 while another runs to 14 and a mean is dragged by that outlier. The model is then refit
  once and the test set is touched once, per seed, per endpoint. The folds are **not** ensembled:
  that would change the model class and make the result incomparable with every single-model
  number in the project.

The cost is K times the featurisation and K+1 times the training per seed. The reported split is
untouched, so every existing number remains comparable.

### What the refit trains on — corrected 2026-12-26

This section said the refit happens "on all of `train_val`". **It does not.** `admet train model
--cv-folds K` refits on the ordinary seed-level train split — the same 447 rows any other run
trains on — for the CV-selected number of epochs, with early stopping off
(`test_the_refit_has_early_stopping_off_by_construction`).

The paragraph was written when the folds were built and the loop that consumes them landed later,
making a different choice; nothing checked the two against each other. Recorded here rather than
silently reworded, because it is the second instance today of a document asserting behaviour the
code did not have (see the gate heatmap in [23-MODEL-RESULTS](23-MODEL-RESULTS.md)).

Refitting on all of `train_val` is the textbook recipe and is worth ~14% more training data on a
640-molecule endpoint. It is **not yet done**, for a reason worth stating:

- It needs a fold on disk whose train side is all of `train_val`, with its own scaler, keep-mask
  and vocabulary fitted on those 511 rows. Reusing the seed-level fold's scaler — fitted on 447 —
  would be the §6 leak this whole section exists to avoid.
- That fold has no held-out rows left, so the refit runs with validation disabled and reports a
  NaN `val_metric`. Reporting the seed-level validation score instead would be reporting a score
  on rows the model just trained on.
- And `n_train` would then differ from every other row in the grid, which is a real cost: the
  benchmark's value is comparability.

So the version built first is the one that changes the least — it fixes *epoch selection*, which
is the documented problem, and leaves the training-set size alone. The train_val refit is a
separate, additive change.

### Measured, end to end, 2026-12-26

`bioavailability_ma`, seed 0, `dnn`, K=3 — the first real cross-validated run:

| run | n_train | n_val | best epoch | val roc-auc | test roc-auc |
|---|---:|---:|---:|---:|---:|
| `cv3f0` | 340 | 171 | 1 | 0.5965 | — |
| `cv3f1` | 341 | 170 | 11 | 0.6515 | — |
| `cv3f2` | 341 | 170 | 2 | 0.7108 | — |
| refit | 447 | 64 | 2 | 0.7889 | **0.7381** |

The folds chose epoch counts 2, 12 and 3; the median is 3 and the refit ran exactly 3 epochs —
note that these are counts, not the 0-based indices the checkpoints carry (`test_the_refit_gets_the_median_epoch_count_not_the_median_index`). Only
the refit carries a test score or writes predictions — the run record holds four rows, three with
a NaN test metric. A CV fold directory carries a test index like any other, so nothing in the data
prevents a fold from scoring it; only the loop's `touch_test` flag does (`test_every_fold_runs_and_none_touches_the_test_set`).

**One seed of one endpoint.** 0.7381 is above the ~0.68–0.71 this endpoint has given before, but a
single seed is not evidence that cross-validated selection helps — the fold AUROCs alone range
0.597 to 0.711, which is the instability this is meant to address, still visible. The comparison
needs all five seeds against the same five without `--cv-folds`.
