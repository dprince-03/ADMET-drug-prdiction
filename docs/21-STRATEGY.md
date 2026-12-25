# 21 — Competitive strategy

> **Revised 2026-12-25.** This document originally specified a no-third-party-weights constraint
> with self-supervised stage-1 on ZINC-250k. That was built, run, and withdrawn the same day on
> the evidence — see the reversal note in [ADR-0014](adr/0014-no-third-party-weights.md). The GNN
> branch is now MiniMol. The sections below are retained as the record of what was tried and what
> it measured, because the scratch-versus-stage-1 comparison is a result the abandoned path paid
> for and the new path cannot produce on its own.

How this project aims at results worth publishing, under one hard constraint: **no third-party model
weights**. Everything is trained here, by this project, on this hardware.

## 1. Vocabulary

Two things share the word "pretraining" and the confusion is expensive. This project uses:

| Term | Meaning |
|---|---|
| **Stage-1 training** | Self-supervised training of *our own* networks on unlabelled molecules. Our code, our GPU, our checkpoint. |
| **Stage-2 fine-tuning** | Supervised training of those same networks on the 22 labelled TDC datasets. |
| **Third-party weights** | Someone else's finished model, downloaded. **Not used anywhere in this project.** |

"A pretrained model" in the literature usually means the third row. Ours is the first. Use *stage-1*
and *stage-2* in code, configs and the write-up, and the ambiguity never arises.

## 2. Why stage-1 exists

The constraint that defines this problem: fifteen of the 22 endpoints have fewer than 2,000 labelled
molecules, and DILI has 475. No architecture trained from scratch on 475 examples learns much about
chemistry — it learns about those 475 molecules.

Stage-1 fixes the input side of that. Unlabelled molecules are abundant: ZINC-250k is a quarter of a
million drug-like structures, ChEMBL is 2.4 million, and neither needs a single lab measurement. A
network that has seen 250,000 molecules arrives at stage 2 already knowing what a benzene ring is,
which substructures co-occur, and what valid chemistry looks like. It then has 475 examples to learn
one specific biological question, rather than 475 examples to learn chemistry *and* the question.

This is the single largest lever available. Models that top these leaderboards do it this way.

### It might not work, and that is the point

Published gains from self-supervised pretraining on small molecular datasets are real but modest —
typically one to three points, and negligible on some endpoints. It is an empirical question, and
this project treats it as one.

The research question:

> Does self-supervised stage-1 training on unlabelled molecules improve multi-view ADMET prediction
> on small datasets, and on which endpoints?

That has a defensible answer whichever way the numbers fall. "Stage-1 helped on the four smallest
endpoints and did nothing on the rest" is a finding. A target-driven framing — "we aimed for 90%" —
survives only one outcome, and the pressure to reach it lands on the evaluation.

## 3. Stage-1 per branch

All three branches get a stage-1, each with an objective suited to its input.

| Branch | Corpus | Objective | Cost on an RTX 3050/3060 |
|---|---|---|---|
| GNN | ZINC-250k | Masked atom prediction: hide 15% of atom features, predict them from neighbours | One night |
| LSTM | ZINC-250k SMILES | Next-token prediction — a SMILES language model | One night |
| CNN | RDKit-rendered images of ZINC molecules | Contrastive: two augmented renderings of the same molecule should embed together | Two nights, rendering included |

ZINC-250k first. ChEMBL's 2.4 million is a later escalation if stage-1 demonstrably helps — a week
of nights rather than one, and only worth it once the small-corpus version has proved the effect.

Checkpoints land in `ml/artifacts/stage1/` with their own cards. They are inputs to stage 2 and are
versioned alongside releases.

## 4. SMILES augmentation

The cheapest meaningful gain in the project, and it applies at both stages.

One molecule has many valid SMILES strings — aspirin can be written a dozen ways, all describing the
same structure. Training only on the canonical form throws that away.

| Where | What |
|---|---|
| Stage-1 | Generate randomised SMILES on the fly. The corpus effectively multiplies. |
| Stage-2 | Each epoch, re-randomise. 640 rows become 6,400 distinct training strings. |
| Inference | Test-time augmentation: predict on five variants of the same molecule, average. |

`Chem.MolToSmiles(mol, doRandom=True)` is the whole implementation. It consistently helps sequence
models in the small-data regime, which is exactly the regime here.

It does not apply to the GNN — a graph has no ordering to randomise — but it does apply to the CNN
through rendering augmentation: rotation, bond-length jitter, different drawing conventions.

## 5. The CNN branch, corrected

[ADR-0004](adr/0004-drop-vgg16.md) replaced VGG16 with a small CNN over the ECFP4 fingerprint
reshaped to 32×64. That was right about VGG16 and weak about the replacement.

**The problem:** a CNN's entire inductive bias is that neighbouring values are related. In a folded
fingerprint, bit 100 and bit 101 are unrelated hashes. There is no locality to exploit, so the
convolutions are doing nothing a plain MLP would not do better.

**The correction:** give the CNN an input with real spatial structure — a 2D depiction of the
molecule, rendered by RDKit. Train our own CNN on it, with stage-1 on rendered ZINC molecules. No
third-party image model.

```python
from rdkit.Chem import Draw
img = Draw.MolToImage(mol, size=(224, 224))
```

**Keep the descriptor MLP as its own path into fusion.** It was carrying most of that branch's real
contribution — logP, TPSA, rotatable bonds are global properties the GNN does not have easily, and
they are why XGBoost is hard to beat. Replacing the fingerprint CNN with an image CNN *and* dropping
the descriptors would trade the most complementary signal for the most redundant one.

Recorded as [ADR-0014](adr/0014-no-third-party-weights.md).

### Honest expectation for this branch

A rendered image is a picture of the graph the GNN already reads directly. Expect the image CNN to be
the most redundant of the three and to contribute least. It stays because the ablation grid is the
deliverable and a three-view comparison is the thesis — not because it is expected to win.

## 6. Per-endpoint targets

A single accuracy figure does not exist here: nine endpoints are regression, and the thirteen
classification endpoints split across AUROC and AUPRC. Targets are per endpoint, measured against
published best.

| Endpoint | Metric | Published best | Realistic target | Note |
|---|---|---|---|---|
| HIA_Hou | AUROC | 0.994 | 0.97+ | Effectively solved; no room |
| Pgp_Broccatelli | AUROC | 0.938 | 0.92+ | Above 0.9 is routine |
| BBB_Martins | AUROC | 0.928 | 0.90+ | Above 0.9 is routine |
| AMES | AUROC | 0.883 | 0.86+ | Large dataset, stable |
| hERG | AUROC | ~0.851–0.871 | 0.83+ | 648 rows, high variance |
| CYP2C9_Veith | AUPRC | 0.789 | 0.76+ | Large dataset |
| CYP2D6_Veith | AUPRC | 0.718 | 0.69+ | Large dataset, harder |
| Bioavailability_Ma | AUROC | 0.756 | 0.72+ | **Ceiling.** 640 rows, noisy labels. |
| CYP3A4_Substrate | AUROC | 0.683 | 0.66+ | **Ceiling.** Barely above informative. |
| DILI | AUROC | ~0.86 honest | 0.84+ | 475 rows; inflated figures circulate |

Read the table this way. Clearing 0.9 is a reasonable expectation on HIA, Pgp and BBB. It is
unreachable on Bioavailability_Ma and CYP3A4_Substrate — for everyone, because of the data. **A result
above roughly 0.80 on Bioavailability_Ma should be treated as a leak** until the overlap and scaler
checks have been rerun.

### 6a. The live leaderboard disagrees with this table, and that is the point

§6 says to fill the remaining endpoints from the live leaderboard at the phase-2 gate rather than
from memory. That was done on **2026-12-25** — every page of
`tdcommons.ai/benchmark/admet_group/` was read and transcribed into
`ml/configs/leaderboard.yaml` with its retrieval date. The full set is there. Four endpoints
disagree with the table above, and the disagreement is not a transcription error:

| Endpoint | This table | Live leaderboard, 2026-12-25 | Which is used |
|---|---|---|---|
| Bioavailability_Ma | 0.756 | **0.942** (MiniMol) | Table. See below. |
| DILI | ~0.86 "honest" | **0.956** (MiniMol) | Table. See below. |
| CYP2C9_Veith | 0.789 | 0.859 (MapLight + GNN) | Leaderboard |
| CYP2D6_Veith | 0.718 | 0.790 (MapLight + GNN) | Leaderboard |

For CYP2C9/2D6_Veith the gap is ordinary leaderboard drift on large, stable datasets — new entries
beat old ones. The live figure is used.

For **Bioavailability_Ma and DILI the gap is the finding**, not noise. A 0.942 AUROC on 640 scaffold-
split molecules, and 0.956 on 475, are the figures §7b predicts: these are the two smallest, noisiest
endpoints in the group, and they are exactly where an audit found a model moving from an honest 0.86
to 0.9422 through overfitting. This document's own rule — *"a result above roughly 0.80 on
Bioavailability_Ma should be treated as a leak until the overlap and scaler checks have been
rerun"* — applies to other people's numbers as readily as to ours.

So both are kept, explicitly labelled, and neither is quietly dropped:

- `ml/configs/leaderboard.yaml` holds the **live published** figure, because the phase-2 comparison
  exists to calibrate the pipeline against what is actually published.
- This table holds the **honest ceiling**, because that is what the project targets and what the
  write-up argues.

A comparison against a number that may itself be leaked calibrates nothing, and reporting the honest
ceiling without acknowledging the published figure looks like cherry-picking. Printing both, with the
reason, is the only version that survives a reviewer.

**Measured so far (phase 2, untuned control):** Bioavailability_Ma `0.7323 ± 0.0166`, which sits just
above the 0.72 target and comfortably below the 0.80 leak threshold — consistent with the ceiling
reading, not the 0.942 one. Tuning *lowered* it to 0.6958, discussed in
[22-BASELINE-RESULTS](22-BASELINE-RESULTS.md) §3.

## 7. Where the room actually is

Not in beating 0.994 on a solved endpoint. Three openings, in order of how achievable they are for
one person on a laptop.

### a. The hard, small endpoints

Bioavailability_Ma and the CYP substrate sets are where improvement still exists and where fewer
groups are optimising. Beating published best on two or three hard endpoints is a stronger result
than ranking fourth on fifteen easy ones, and it is the realistic target.

### b. Being the entry that reproduces

Published audits of the top-ranked ADMET models on these leaderboards have found reproducibility
failures, data leakage and overfitting. One top-ranked model deployed but could not execute because
of library incompatibilities in its own inference pipeline; an audit's own overfitting experiment
moved DILI from an honest 0.86 to 0.9422.

Beating a number produced by a leaky model is not beating anything. An entry with five seeds,
scaffold splits honoured, leakage tested by assertion, every result traceable to a commit, and a
container anyone can run, is a genuine contribution — and it is achievable, which beating 0.994 is
not.

### c. Calibrated uncertainty

Almost nothing on the leaderboard reports it. Conformal prediction gives statistically guaranteed
coverage — "this value lies in this interval 90% of the time" — in a few hundred lines on top of what
is already planned. A model that says when it does not know is more useful to a working chemist than
one that is 0.01 AUROC better, and it pairs naturally with the applicability-domain flag already
specified in [ADR-0010](adr/0010-per-endpoint-applicability-domain.md).

## 8. What this changes in the plan

| Document | Change |
|---|---|
| [04-DATA](04-DATA.md) | ZINC-250k promoted from optional to a required stage-1 corpus |
| [05-MODELS](05-MODELS.md) | Stage-1 objectives per branch; CNN input changed to rendered images; SMILES augmentation |
| [06-EVALUATION](06-EVALUATION.md) | Stage-1 vs from-scratch becomes an ablation axis; per-endpoint targets added |
| [07-PROJECT-PLAN](07-PROJECT-PLAN.md) | Phase 5 restructured around the stage-1 experiment |
| [ADR-0004](adr/0004-drop-vgg16.md) | Amended: fingerprint grid → rendered images |
| [ADR-0014](adr/0014-no-third-party-weights.md) | New: no third-party weights, two-stage training |

### Cost

Roughly two to three weeks part-time on top of the existing plan: build the ZINC corpus, implement
three stage-1 objectives, train them overnight, then run the stage-1-versus-scratch ablation.

The ablation grid doubles: every configuration runs with and without stage-1, so 6 configurations ×
2 regimes × 22 endpoints × 5 seeds = **1,320 runs**.

> **Measured, 2026-12-25 — this is not an overnight job.** The estimate above was written before
> anything had been timed. On the project's hardware (RTX 3050/3060, 16 cores) a `gnn` run on
> `ames` takes ~3.5 minutes at 300 max epochs with early-stopping patience 30. Scaled across the
> 22 endpoints by molecule count, that is ~3.2 h for one GNN-class configuration, and the image
> configurations cost two to three times more because the CNN reads a 224×224 depiction:
>
> | | scratch | both regimes |
> |---|---|---|
> | Estimated wall-clock | **~37 h** | **~74 h** |
>
> Three days of continuous compute, not one night. Most of each run is spent *after* its best
> epoch, serving out the 30-epoch patience, which is inherent to the protocol rather than a
> waste to optimise away. The practical consequence is that the grid runs in configuration
> priority order and partial results are reported as partial, not that the hardware is
> inadequate.

## 9. Rules

1. No third-party model weights, anywhere, at any stage.
2. Stage-1 and stage-2 are the terms. Never "pretrained model" unqualified.
3. Stage-1 is reported as an ablation, not assumed to help.
4. Targets are per endpoint. No aggregate accuracy figure is ever quoted.
5. The descriptor path into fusion survives the CNN change.
6. A result above its endpoint's published best is treated as a leak until re-verified.
