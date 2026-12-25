# 06 — Evaluation

## 1. Protocol

TDC's official protocol, unmodified.

1. Load `train_val` and `test` from `admet_group.get(name)`.
2. For each seed in `[0, 1, 2, 3, 4]`: split `train_val` into train and validation by scaffold.
3. Fit scalers on the training fold only.
4. Train with early stopping on the validation metric.
5. Predict on `test`. Once.
6. Score through `group.evaluate(predictions)` so the metric definition matches the leaderboard.
7. Report mean ± standard deviation across the five seeds.

Single-seed numbers are not comparable to anything published and are not reported.

## 2. Metrics

The metric is fixed per dataset and is not a choice.

| Metric | Datasets | Direction |
|---|---|---|
| MAE | Caco2_Wang, Lipophilicity_AstraZeneca, Solubility_AqSolDB, PPBR_AZ, LD50_Zhu | lower is better |
| Spearman | VDss_Lombardo, Half_Life_Obach, Clearance_Hepatocyte_AZ, Clearance_Microsome_AZ | higher is better |
| AUROC | HIA_Hou, Pgp_Broccatelli, Bioavailability_Ma, BBB_Martins, CYP3A4_Substrate_CarbonMangels, hERG, AMES, DILI | higher is better |
| AUPRC | CYP2C9_Veith, CYP2D6_Veith, CYP3A4_Veith, CYP2C9_Substrate_CarbonMangels, CYP2D6_Substrate_CarbonMangels | higher is better |

**Never report accuracy on these classification endpoints.** Several are imbalanced enough that a
constant predictor scores well; accuracy would be misleading and an examiner will say so.

Spearman is used where rank matters more than absolute value — for VDss, half-life and clearance,
getting the ordering right is the useful thing, and the values span orders of magnitude.

## 3. Leakage checklist

Run through this before trusting any result. In likelihood order:

| # | Trap | Guard |
|---|---|---|
| 1 | Scaler fitted on all the data before splitting | Fit inside the training fold; `tests/test_no_scaler_leak.py` |
| 2 | Early stopping or model selection on the test set | Validation carved from `train_val`; test touched once |
| 3 | Duplicate molecules across train and test under different SMILES | Canonicalise, then compare by InChIKey; pipeline fails on overlap |
| 4 | Ablation configuration chosen by test score | Choose on validation, report on test |
| 5 | Random split instead of scaffold split | Use TDC splits; assert no scaffold spans partitions |
| 6 | Target scaler fitted including validation rows | Same guard as 1 |
| 7 | Hyperparameters tuned on test across many runs | Optuna runs against validation only |

Trap 3 is the most common way a model in this field reports a number it cannot reproduce. Trap 1 is
the most common silent one.

## 4. Per-endpoint targets

No single accuracy figure exists: nine endpoints are regression, and the thirteen classification
endpoints split across AUROC and AUPRC. Targets are per endpoint, measured against published best.
The full table, its reasoning, and the live-leaderboard reconciliation live in
[21-STRATEGY](21-STRATEGY.md) §6 and are not duplicated here.

Two readings matter. Clearing 0.9 is reasonable on HIA, Pgp and BBB. It is unreachable on
Bioavailability_Ma and CYP3A4_Substrate, for everyone, because of the data. **A result above roughly
0.80 on Bioavailability_Ma is treated as a leak** until the overlap and scaler checks have been
rerun — and the same standard is applied to other people's published numbers, which is why
21-STRATEGY §6a keeps the honest ceiling beside the live leaderboard figure rather than choosing one.

## 4a. The ablation grid — this is the result

**Six configurations × two training regimes × 22 endpoints × 5 seeds = 1,320 runs.**

| Configuration | What it isolates |
|---|---|
| `xgboost` | The control |
| `dnn` | An MLP on the same fingerprint + descriptors — isolates whether *graph structure* earns its place |
| `gnn` | Whether the graph view alone beats both controls |
| `gnn+lstm` | What the sequence view adds |
| `gnn+cnn` | What the image and descriptor views add |
| `gnn+lstm+cnn` (gated) | Whether full fusion beats its best component |

Crossed with:

| Regime | Meaning |
|---|---|
| `scratch` | Stage-2 only, random initialisation |
| `stage1` | Stage-1 on ZINC-250k, then stage-2 |

**The `dnn` configuration is worth its hour.** XGBoost tells you whether deep learning helps at all;
an MLP on identical features tells you whether the *graph structure* helps. If the GNN cannot beat an
MLP fed the same fingerprint, message passing contributed nothing — and that is better learned in
phase 3 than in the write-up.

The `stage1` axis is the project's research question ([21-STRATEGY](21-STRATEGY.md) §2) and is
reported in both directions.

Output: `ml/results/ablation.parquet`, with columns
`dataset, model, regime, seed, metric, test_score, val_score, n_train, n_test, epochs_run,
best_epoch, params, gates, git_sha`. The identity of a row is
`(dataset, seed, model, regime)` — all four, so writing one configuration cannot overwrite
another's rows.

**Cost.** ~37 h of wall-clock for the scratch regime and ~74 h for both, measured on this
hardware; see [21-STRATEGY](21-STRATEGY.md) §8. Configurations are therefore run in priority
order — `gnn`, `dnn`, `gnn_lstm`, then the image configurations — and a partial grid is reported
as partial rather than held back.

The headline table in the write-up is this grid, collapsed to mean ± std, with the winner per row
marked. A model that loses to XGBoost on an endpoint is shown as losing on that endpoint.

## 5. Gate analysis — the interesting result

For each endpoint, average the **four** gate values over the test set and write to
`results/gates.parquet` with columns `dataset, gate_gnn, gate_lstm, gate_cnn, gate_descriptors`.

This answers a question no accuracy number can: *which representation does each ADMET property
depend on?* Expect patterns worth discussing — for instance, substructure-driven endpoints leaning
on the graph branch, and bulk-property endpoints leaning on descriptors.

Present as a heatmap: 22 rows, 4 columns. The descriptor path is gated separately from the image
CNN ([05-MODELS](05-MODELS.md) §5) precisely so this heatmap can distinguish *bulk physicochemical
property* from *image view* — collapsing them would make its most informative column unreadable.

## 6. Comparison against published results

A table placing the control and the best fusion configuration beside the published leaderboard for
each endpoint. The purpose is calibration, not competition — if the control is far off published
numbers for its model class, the pipeline is broken.

Generated, never hand-written:

```bash
admet eval leaderboard --results ../results/baseline.parquet
```

The published figures are transcribed once into `ml/configs/leaderboard.yaml`, with the retrieval
date and source URL recorded beside them, and are reference data only — a result that moved because
somebody compared it against that file would be worthless.

Two things make the comparison looser than it looks, and both are recorded in the file rather than
glossed:

- The leaderboard publishes no clean "fingerprint + gradient-boosted tree" row. Where a genuinely
  tree-based entry exists (`XG Boost`, `Gradient Boost`, `Random Forest`, `RFStacker`, an LGBM
  ensemble) it is used and marked as such; elsewhere the nearest entry is an MLP on descriptors,
  which is a different model class.
- `MapLight` ranks high on most boards but states no model class on its page, so it is recorded
  separately and not counted as ours.

The gap is computed **direction-aware** — nine endpoints are scored by MAE, where larger is worse.
A gap computed without consulting the metric's direction would report every MAE loss as a win, and
the phase 2 gate would pass with a broken pipeline, which is the one thing it exists to catch.

## 7. Error analysis

For the three endpoints where the fusion model performs worst:

- The 20 molecules with the largest error, with structures drawn
- Error against molecular weight, against Tanimoto distance to the nearest training molecule, and
  against scaffold frequency
- Whether failures cluster by chemical class

This is a section of the write-up, not an optional extra. It is where the honest discussion of
limitations comes from.

## 8. Feasibility model evaluation

Summarised here; the full specification is in [13-FEASIBILITY](13-FEASIBILITY.md).

| Metric | Definition |
|---|---|
| Top-1 / top-3 / top-5 / top-10 accuracy | Exact match of canonicalised predicted reactants against the recorded reaction |
| Invalid SMILES rate | Fraction of beam outputs that fail RDKit parsing |
| Coverage | Fraction of test products for which any beam output is a valid molecule set |

Report all four. The invalid-SMILES rate is the one people omit and the one that reveals whether the
decoder learned chemistry or learned to emit plausible-looking strings.

## 9. Reporting standards

- Every number carries its standard deviation across seeds.
- Every table states the split and the number of seeds.
- Negative results are stated plainly, in the same table as the positive ones.
- Any deviation from the TDC protocol is stated in the caption; there should be none.
- Figures are generated by a script from `results/*.parquet`, never assembled by hand.

## 10. What good looks like

A realistic, complete outcome for this project:

- The control is strong and sometimes unbeaten.
- The GNN matches or beats it on roughly a third to a half of the endpoints.
- Fusion adds a small, inconsistent improvement — meaningful on a few endpoints, negative on others.
- The gate analysis shows an interpretable pattern.
- Everything reproduces.

That is a finished piece of work. Claiming more than it would not survive scrutiny.
