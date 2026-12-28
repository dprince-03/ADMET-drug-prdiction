# 21 — Baseline results (phase 2)

The XGBoost control on ECFP4 + RDKit descriptors, across all 22 TDC ADMET endpoints and 5 seeds.
This is the phase 2 record. Regenerate the tables, never hand-edit them:

```bash
admet baseline --dataset all --seeds 0,1,2,3,4 --trials 20
admet eval leaderboard
```

**Status as of 2026-12-25:** the untuned sweep is complete and is the table below. The tuned sweep
(20 Optuna trials per endpoint-seed) is running; this document is updated with its numbers when it
lands, and the untuned table is kept beside it rather than overwritten.

## 1. What the control is for

Not to win. From [07-PROJECT-PLAN](07-PROJECT-PLAN.md) §Phase 2: *"If the control cannot reproduce
roughly what the literature reports, the fault is in the data pipeline, and every neural number
produced afterwards will be wrong in the same way."* The question is whether the features and
labels reaching the model are the right ones — not whether the hyperparameters are competitive.

## 2. Untuned sweep — 22 endpoints × 5 seeds

XGBoost defaults, no tuning. Mean ± standard deviation across seeds 0–4, ddof=1.

| Endpoint | Metric | Control | Published same-class | Published top | Gap |
|---|---|---|---|---|---|
| ames | AUROC | 0.8457 ± 0.0077 | 0.823 | 0.871 | **−2.8%** |
| bbb_martins | AUROC | 0.9009 ± 0.0081 | 0.908 \* | 0.924 | +0.8% |
| bioavailability_ma | AUROC | 0.7323 ± 0.0166 | 0.918 | 0.942 | **+20.2%** |
| caco2_wang | MAE | 0.3195 ± 0.0176 | 0.274 \* | 0.256 | **+16.6%** |
| clearance_hepatocyte_az | Spearman | 0.4568 ± 0.0367 | 0.382 | 0.536 | **−19.6%** |
| clearance_microsome_az | Spearman | 0.5040 ± 0.0310 | 0.625 \* | 0.630 | **+19.4%** |
| cyp2c9_substrate_carbonmangels | AUPRC | 0.3447 ± 0.0095 | 0.437 \* | 0.474 | **+21.1%** |
| cyp2c9_veith | AUPRC | 0.7637 ± 0.0079 | 0.767 \* | 0.859 | +0.4% |
| cyp2d6_substrate_carbonmangels | AUPRC | 0.6504 ± 0.0332 | 0.677 | 0.736 | +3.9% |
| cyp2d6_veith | AUPRC | 0.6601 ± 0.0111 | 0.616 | 0.790 | −7.2% |
| cyp3a4_substrate_carbonmangels | AUROC | 0.6278 ± 0.0220 | 0.639 | 0.667 | +1.8% |
| cyp3a4_veith | AUPRC | 0.8675 ± 0.0025 | 0.829 | 0.916 | −4.7% |
| dili | AUROC | 0.8895 ± 0.0429 | 0.875 | 0.956 | −1.7% |
| half_life_obach | Spearman | 0.3723 ± 0.0917 | 0.329 | 0.576 | −13.2% |
| herg | AUROC | 0.8108 ± 0.0272 | 0.841 | 0.880 | +3.6% |
| hia_hou | AUROC | 0.9757 ± 0.0076 | 0.988 \* | 0.993 | +1.2% |
| ld50_zhu | MAE | 0.6441 ± 0.0157 | 0.588 | 0.552 | +9.6% |
| lipophilicity_astrazeneca | MAE | 0.5795 ± 0.0222 | 0.574 | 0.456 | +0.9% |
| pgp_broccatelli | AUROC | 0.9103 ± 0.0244 | 0.918 | 0.938 | +0.8% |
| ppbr_az | MAE | 7.7906 ± 0.2437 | 7.440 \* | 7.440 | +4.7% |
| solubility_aqsoldb | MAE | 0.8417 ± 0.0176 | 0.827 | 0.741 | +1.8% |
| vdss_lombardo | Spearman | 0.4881 ± 0.0211 | 0.561 | 0.713 | +13.0% |

`*` = the published comparison is a genuinely tree-based method. Unmarked rows compare against an
MLP on descriptors, the closest entry the leaderboard publishes — a different model class, so those
comparisons are looser than they look. Gap is **direction-aware**: positive means we fall short,
negative means we beat the published figure. See [06-EVALUATION](06-EVALUATION.md) §6.

**18 of 22 within 15% of the published same-class figure, untuned.**

## 3. The four that fall short

Reported as losses, per CLAUDE.md §4.

| Endpoint | Gap | Reading |
|---|---|---|
| `cyp2c9_substrate_carbonmangels` | +21.1% | 669 compounds, AUPRC on an imbalanced set — the metric most sensitive to threshold-free ranking on a small positive class. A 2-trial spot check moved it to 0.4034 (+7.7%, inside tolerance), so this one is a tuning gap, not a pipeline gap. |
| `bioavailability_ma` | +20.2% | 640 compounds, the smallest in the group. The published comparison is an MLP on descriptors, and the whole top-10 sits in 0.92–0.94 while `Basic ML` — the nearest thing to an untuned conventional model — sits at 0.818. Against 0.818 the control is +10.5%. Worth revisiting after tuning. |
| `clearance_microsome_az` | +19.4% | Compared against `RFStacker`, a stacked ensemble. A single gradient-boosted tree losing to a stack by this much is expected rather than alarming. |
| `caco2_wang` | +16.6% | Compared against a published `XG Boost` at 0.274 — the closest like-for-like in the whole table, which makes this the most informative row. An early-stopping spot check moved it to 0.2921 (+6.6%, inside tolerance). |

The two endpoints where a cheap spot check already closed the gap (`caco2_wang`, `cyp2c9_substrate`)
both point the same way: these are hyperparameter gaps, not feature or label gaps. That is the
answer phase 2 was asking for.

## 4. Where the control beats published same-class

`ames` (−2.8%), `cyp2d6_veith` (−7.2%), `cyp3a4_veith` (−4.7%), `dili` (−1.7%),
`half_life_obach` (−13.2%), `clearance_hepatocyte_az` (−19.6%).

These are **not** a result to celebrate. Every one compares against an MLP on descriptors rather
than a tree, and a gradient-boosted tree beating an MLP on tabular molecular features is the
ordinary finding in this field, not a discovery. They are listed for completeness.

## 5. Method notes

- **Features.** 2048-bit ECFP4 (radius 2) flattened, plus the RDKit descriptors surviving
  `select_columns` — non-finite dropped, constant-on-train dropped, and anything exceeding
  `MAX_ABS_DESCRIPTOR = 1e12` dropped. That last filter exists because `Ipc` reaches ~3.6×10³¹ and
  destroyed a linear probe before it was added ([04-DATA](04-DATA.md)).
- **Scaling.** `StandardScaler` fitted on the train fold only, applied to validation and test
  (CLAUDE.md §6).
- **Splits.** TDC's own, for both validation and test ([ADR-0013](adr/0013-tdc-supplied-validation-split.md)).
- **Tree count.** Decided by early stopping against **validation**, not searched. `best_iteration`
  records what it chose.
- **Test fold.** Read once per endpoint per seed, after every choice is made (CLAUDE.md §5). `tune()`
  is handed train and validation arrays and has no parameter through which a test fold could
  arrive — asserted in `tests/test_baseline.py`.

## 6. The caveat that outranks all of the above

**No number here is leaderboard-comparable yet.** The datasets were fetched from a Hugging Face
mirror while Harvard Dataverse was down, and the archive hash has not been checked against the
official source. See [12-RISKS](12-RISKS.md) R-14. Until that check passes, these are internally
consistent results against a mirror, and the comparison in §2 is indicative only.
