# ADR-0014 — No third-party weights; two-stage training of our own networks

**Status:** Reversed 2026-12-25 · **Date:** 2026-12-25 · Amends ADR-0004

> **Numbering note.** [21-STRATEGY](../21-STRATEGY.md) and the strategy brief refer to this decision
> as *ADR-0011*. That number was already taken by
> [0011-no-user-accounts](0011-no-user-accounts.md), committed earlier, and 0012–0013 are also in
> use. Renumbering committed ADRs would break inbound links from `04-DATA`, `16-BACKEND` and
> `CLAUDE.md`, so this decision takes the next free number. The content is unchanged. Anywhere the
> prose says "ADR-0011" about third-party weights, it means this file.

## Reversal, 2026-12-25 — same day it was adopted

**The no-third-party-weights constraint is withdrawn. The GNN branch is MiniMol.**

Decided by the project owner on 2026-12-25, deliberately and with the cost understood, rather
than drifting. Everything below the horizontal rule is retained as the record of the original
decision and its reasoning.

> **Numbering note.** The revision notes circulated with this reversal refer to it as
> "ADR-0011". ADR-0011 in this repository is *no user accounts*. The weights decision is, and
> has always been, **ADR-0014** — this file. Cross-references elsewhere should say 0014.

### Why: the constraint was tested by experiment, and it did not pay

It was adopted in the morning and measured the same day. Self-supervised stage-1 on ZINC-250k
was built and run in full.

| Finding | Evidence |
|---|---|
| The pretext task saturates almost immediately | 8,000 molecules × 1 epoch: 0.1294. 244,425 × 30 epochs: 0.1236. Roughly 900× the compute for 4.5%. |
| Stage-1 helps, inconsistently | clearance +0.0745 (p=0.014), BBB +0.0274 (p=0.110), bioavailability −0.0434 — but that endpoint is near chance and so uninformative |
| Depth is not the limiting factor | 3 vs 5 layers on clearance: 0.4044 vs 0.4042, p=0.989 |
| Capacity helps weakly | 14× smaller: +0.0505 on clearance, p=0.091. Direction consistent, significance absent at 5 seeds. |
| Capacity and gradient flow are not the constraint | The GNN memorises 100 molecules to train AUROC 1.0000 |
| The DNN baseline beat every GNN configuration | all three endpoints |

The constraint cost more than it bought. MiniMol's published figures exceed our DNN baseline on
these endpoints, and nothing built under the constraint came close.

### Licence, checked before adopting — and the answer is qualified

| What | Finding |
|---|---|
| Source code | **MIT**, "Copyright (c) 2024 Graphcore Ltd." |
| Weights | Shipped **inside** the MIT-licensed wheel, at `minimol/ckpts/minimol_v1/state_dict.pth` (20.8 MB). Loaded from package resources; nothing is downloaded at runtime. |
| Distribution metadata | `License-File: LICENSE` — the MIT text applies to the distribution, which contains the checkpoint. `License: UNKNOWN` in the legacy field, which modern packaging leaves unset when `License-File` is used. |
| Commercial use, redistribution, derivatives | Permitted by the MIT grant, provided the copyright and permission notice travel with it. |

**The qualification, stated rather than glossed:** the README and the PyPI page both phrase it as
"the included code is released under the MIT license". No document anywhere says the word
*weights*. The basis for treating them as MIT is that they are distributed inside a package whose
packaging metadata applies that licence to the whole distribution, and no separate or conflicting
weights licence exists. That is a reasonable reading, not an explicit grant. If this work is ever
published or commercialised, ask Graphcore to confirm in writing.

**Obligation accepted:** the MIT notice ships with any artefact of ours containing these weights,
and the paper is cited — Kläser et al., *MiniMol: A Parameter-Efficient Foundation Model for
Molecular Learning*, arXiv:2404.14986.

**A second licence sits underneath the first, found on 2026-12-25 while measuring pretraining
overlap.** The weights are MIT, but they were trained on Graphium's LargeMix, published on Zenodo
record 8206704 under **CC BY-NC-SA 4.0** — non-commercial, share-alike. Whether a trained weight
is a derivative of its training data is unsettled, and we are not going to settle it here. What
can be said plainly: the "commercial use permitted" row above rests on the MIT grant over the
weights alone, and there is a non-commercial licence one step upstream of them. The written
confirmation to ask Graphcore for should name the training data as well as the weights.

For the measurement itself this changes nothing — reading a corpus to count InChIKeys is neither
commercial use nor redistribution, and no part of LargeMix enters training here.

### What it costs

The research question narrows. *"Does self-supervised stage-1 training help a GNN on small ADMET
datasets?"* was answerable only while we trained the encoder. It becomes *"what does multi-view
fusion add on top of a foundation model?"*, which is a more crowded question with a smaller
claim attached.

### What is kept

The scratch and stage-1 runs on three endpoints **stay in the results as configurations**, not
deleted:

| Config | What it is | Measured |
|---|---|---|
| `gnn_scratch` | our GINE, random init | BBB 0.869, clearance 0.404, bioavailability 0.586 |
| `gnn_ssl` | our GINE, stage-1 on ZINC-250k | BBB 0.897, clearance 0.479 |
| `gnn_minimol` | MiniMol embeddings | to be measured |

The gap between the second and third quantifies **the return on pretraining scale** — 250k
unlabelled molecules against 6M molecules and ~500M labels across ~3,300 tasks. That is a finding
the abandoned path paid for, and the new path cannot produce it alone.

### What survives from the original decision and still binds

- **Terminology.** stage-1 is pretraining, whoever did it; stage-2 is fine-tuning on the 22
  labelled datasets. Never "pretrained model" unqualified.
- **Attribution.** Any result obtained with MiniMol is labelled as such in every table.

---

## Context

Published models that top the TDC ADMET leaderboards generally owe their position to pretraining on
large unlabelled molecular corpora. The obvious route to competitive numbers is to download one —
MiniMol, MolE, Uni-Mol, ChemBERTa, ImageMol — and fine-tune it.

The project owner has ruled that out: **no model weights trained by anyone else.**

This is corroborated by what the leaderboard actually shows. Of the 22 benchmarks read on
2026-12-25, MiniMol — a pretrained molecular foundation model — tops six, and MapLight + GNN tops
six more; `ContextPred` and `AttrMasking`, both self-supervised pretraining methods, place highly
across the board. The lever is real, and it is pretraining.

## Decision

**No third-party weights, at any stage, in any branch.** Instead, two training stages run entirely
here:

- **Stage 1** — self-supervised training of our own GNN, LSTM and CNN on unlabelled molecules from
  ZINC-250k. Our architectures, our code, our GPU, our checkpoints.
- **Stage 2** — supervised fine-tuning of those same networks on the 22 labelled TDC datasets.

The CNN branch's input changes from a reshaped ECFP4 fingerprint to a 2D molecular depiction rendered
by RDKit, with its own stage-1 on rendered ZINC molecules.

## Rationale

**Why the constraint is workable.** The lever that makes pretrained models strong is the pretraining,
not the fact that someone else did it. Running stage 1 on 250,000 molecules is an overnight job on an
RTX 3050 or 3060. The gain will be smaller than a model pretrained on millions with a research team's
compute — but the mechanism is the same, and the result is entirely the project's own.

**Why it is arguably a better project.** With downloaded weights, the contribution is "we fine-tuned
MiniMol and fused three views." With stage 1 built here, the contribution includes the pretraining
itself, and the project can answer *whether it helped* — which is a research question rather than an
engineering result.

**Why the CNN input changes.** ADR-0004 correctly rejected VGG16 and ImageNet weights, then replaced
them with a small CNN over a fingerprint reshaped to 32×64. That replacement is weakly motivated: a
convolution assumes neighbouring values are related, and adjacent bits in a folded fingerprint are
unrelated hashes. A rendered 2D depiction has genuine spatial structure, and a CNN trained on
rendered ZINC molecules exploits it. ImageMol does the same thing with downloaded weights and is
therefore excluded; the architecture is adopted, the weights are not.

**Why the descriptor MLP survives.** It was carrying most of the old branch's contribution. Global
physicochemical descriptors — logP, TPSA, rotatable bonds — are what make the XGBoost baseline hard
to beat, and they are the least redundant signal in the model. It keeps its own path into fusion
independent of the image CNN.

**Naming.** "Pretrained model" is used in the literature both for a training stage and for a
downloaded artefact, and the ambiguity caused real confusion in planning. This project says
**stage-1 training** and **stage-2 fine-tuning** throughout, in code, configs and the write-up.

## Consequences

- Two to three weeks of additional work: corpus preparation, three stage-1 objectives, training runs,
  and the stage-1-versus-scratch ablation.
- The ablation grid doubles — every configuration runs with and without stage-1. 6 configurations ×
  2 regimes × 22 endpoints × 5 seeds = 1,320 runs. Most are minutes, so this is an overnight job
  rather than new hardware.
- Stage-1 checkpoints become versioned artefacts in `ml/artifacts/stage1/`, each with a card.
- Expected gains are modest: one to three points on small endpoints, possibly nothing on some.
  Reported as measured, in either direction.
- Results will likely remain below models pretrained at far greater scale on some endpoints. That is
  an accepted and stated cost of the constraint, and it belongs in the limitations section rather
  than being glossed.
- Rendering adds a step to CNN featurisation, cached to disk like every other featuriser.
- Nothing crossing the network is anything but data: TDC datasets, ZINC molecules, USPTO reactions.
  **No weights.**

### What this invalidates in work already done

Phase 1 wrote `fingerprints.npy` as a `[N, 1, 32, 64]` grid specifically for the old CNN branch. That
artefact is **not** deleted: the flattened form is the XGBoost baseline's feature matrix and remains
correct for it. What changes is that the *CNN branch* no longer reads it. A new image featuriser
writes alongside it rather than replacing it.

## Alternatives rejected

- **Fine-tune a public foundation model** — the strongest route to leaderboard numbers, and excluded
  by the constraint.
- **ImageMol for the CNN branch** — downloaded weights, and the architecture can be rebuilt here.
- **Skip stage 1 entirely** — leaves the from-scratch networks learning chemistry from 475 examples,
  which is the weakness the whole strategy exists to address. Phase 3 produced direct evidence for
  this: the GNN scored 0.8018 AUROC on AMES against the control's 0.8399, trained from random
  initialisation on 5,100 molecules.
- **Stage 1 on ChEMBL's 2.4M from the start** — a week of nights for an effect not yet demonstrated.
  Escalate only after ZINC-250k shows it works.
