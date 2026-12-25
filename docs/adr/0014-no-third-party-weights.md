# ADR-0014 — No third-party weights; two-stage training of our own networks

**Status:** Accepted · **Date:** 2026-12-25 · **Amends** [ADR-0004](0004-drop-vgg16.md) · **Implements** [21-STRATEGY](../21-STRATEGY.md)

> **Numbering note.** [21-STRATEGY](../21-STRATEGY.md) and the strategy brief refer to this decision
> as *ADR-0011*. That number was already taken by
> [0011-no-user-accounts](0011-no-user-accounts.md), committed earlier, and 0012–0013 are also in
> use. Renumbering committed ADRs would break inbound links from `04-DATA`, `16-BACKEND` and
> `CLAUDE.md`, so this decision takes the next free number. The content is unchanged. Anywhere the
> prose says "ADR-0011" about third-party weights, it means this file.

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
