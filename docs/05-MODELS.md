# 05 — Models

> **Revised 2026-12-25.** The GNN branch is **MiniMol**, a published GINE-based foundation model.
> The no-third-party-weights constraint was built, tested by experiment and withdrawn the same
> day — see the reversal note in [ADR-0014](adr/0014-no-third-party-weights.md). The LSTM and CNN
> branches are still trained here. Terminology is unchanged: **stage-1** is pretraining, whoever
> did it; **stage-2** is fine-tuning on the 22 labelled datasets.
>
> **MiniMol's own design is the same finding from the other direction.** It produces embeddings
> consumed by a simple MLP. That is what our own ablation found: the DNN baseline wins because
> fingerprints and descriptors are already a good representation, and a GNN trained on 447
> examples cannot build one. MiniMol supplies the representation; the MLP does the rest.
>
> **Retained as configurations, not replaced.** `gnn_scratch` (our GINE, random init — BBB 0.869,
> clearance 0.404, bioavailability 0.586) and `gnn_ssl` (our GINE, stage-1 on ZINC-250k — BBB
> 0.897, clearance 0.479) stay in the ablation grid beside `gnn_minimol`. The gap between the
> second and third quantifies the return on pretraining scale: 250k unlabelled molecules against
> 6M molecules and ~500M labels.
>
> **Architecture findings kept for the write-up.** Depth is irrelevant here (3 vs 5 layers on
> clearance: 0.4044 vs 0.4042, p=0.989). Capacity helps weakly (14x fewer parameters, +0.0505 on
> clearance, p=0.091). `bioavailability_ma` is uninformative for architecture work — every
> configuration landed between 0.543 and 0.586 against a chance level of 0.500. The model
> memorises 100 molecules to train AUROC 1.0000, so capacity and gradient flow were never the
> constraint; learning a representation from a few hundred labelled examples is.

Every default below is a starting point written into `configs/`, not a constant in a module.

---

## 1. Baseline — XGBoost (the control)

Built first. Everything else is measured against it.

| Property | Value |
|---|---|
| Features | ECFP4 (2048 bits, radius 2) ‖ RDKit descriptors (~200, standardised) |
| Model | `XGBRegressor` or `XGBClassifier` |
| `n_estimators` | 1000, early stopping on validation |
| `max_depth` | 6 |
| `learning_rate` | 0.05 |
| `subsample` / `colsample_bytree` | 0.8 / 0.8 |
| `min_child_weight` | 1 |
| Imbalance | `scale_pos_weight` = negative/positive ratio, classification only |
| Tuning | Optuna, 50 trials on validation, per endpoint |

This is not a formality. On the TDC ADMET leaderboard a tuned gradient-boosted tree on fingerprints
and descriptors ranks first on roughly half the 22 tasks. Expect it to win often.

---

## 2. GNN branch — the primary encoder

| Property | Value |
|---|---|
| Layer type | GINE (`torch_geometric.nn.GINEConv`), edge-feature aware |
| Depth | 5 message-passing layers |
| Hidden dim | 300 |
| Normalisation | BatchNorm after each layer |
| Activation | ReLU |
| Dropout | 0.2 between layers |
| Residuals | Yes, from layer 2 onward |
| Readout | concat(global_mean_pool, global_max_pool) → Linear → 256 |
| Output | `[B, 256]` |

**Node features (9):** atomic number (embedded), degree, formal charge, hybridisation (one-hot),
aromaticity, total hydrogen count, ring membership, chirality tag, atomic mass.
**Edge features (4):** bond type (one-hot), conjugation, ring membership, stereo configuration.

Hydrogens stay implicit; the hydrogen-count node feature carries them, keeping graphs small.

**Alternative to try in phase 5:** AttentiveFP (`torch_geometric.nn.AttentiveFP`), which adds
attention-based readout and is strong on small molecular datasets. Chemprop-style directed message
passing is the other credible option and is what the current leaderboard leader uses.

---

## 3. LSTM branch — the sequence encoder

| Property | Value |
|---|---|
| Tokeniser | Chemistry-aware regex; `Cl`, `Br`, bracketed atoms and ring digits are single tokens |
| Vocabulary | ~60 symbols, built from the training split only |
| Max length | 128 tokens, padded, with attention mask |
| Embedding | 128 |
| Layers | 2, bidirectional |
| Hidden | 256 per direction |
| Dropout | 0.3 between layers |
| Readout | concat of final forward and backward hidden states → Linear → 256 |
| Output | `[B, 256]` |

Input is the **canonical** SMILES string. Without canonicalisation the same molecule produces
several different strings and the model wastes capacity learning that they are equivalent.

Expect this branch to be the weakest on the 475–700-row endpoints and competitive on Solubility,
AMES, LD50 and the CYP inhibition sets, where there are thousands of rows. That contrast is itself a
reportable finding about when sequence models earn their place.

The regex, for reference:

```python
SMILES_PATTERN = (
    r"(\[[^\]]+]|Br?|Cl?|N|O|S|P|F|I|b|c|n|o|s|p"
    r"|\(|\)|\.|=|#|-|\+|\\\\|\/|:|~|@|\?|>|\*|\$|\%[0-9]{2}|[0-9])"
)
```

---

## 4. CNN branch — the image encoder

| Property | Value |
|---|---|
| Input A | RDKit-rendered 2D depiction, 224×224 greyscale |
| Input B | ~200 RDKit descriptors, standardised — **its own path into fusion** |
| Conv blocks | 4 × (Conv2d 3×3 → BatchNorm → ReLU → MaxPool 2×2) |
| Channels | 32 → 64 → 128 → 128 |
| Readout A | Global average pool → 128 |
| Readout B | Descriptor MLP: 200 → 128 → 64 |
| Output | image 128, descriptors 64 |

```python
from rdkit.Chem import Draw
img = Draw.MolToImage(mol, size=(224, 224))
```

**Stage-1 objective:** contrastive. Two augmented renderings of the same molecule — rotated, jittered
bond lengths, different drawing conventions — should embed close together; renderings of different
molecules should not. Two nights including rendering.

**Why not the fingerprint grid.** An earlier version of this plan convolved over an ECFP4 fingerprint
reshaped to 32×64. A convolution assumes neighbouring values are related, and adjacent bits in a
folded fingerprint are unrelated hashes — there is no locality to exploit, so the conv layers did
nothing an MLP would not do better. A rendered depiction has real spatial structure. See
[ADR-0014](adr/0014-no-third-party-weights.md).

**VGG16 and ImageMol are both excluded.** VGG16 carries ImageNet features that encode photographic
texture, which transfers nothing to a line drawing. ImageMol is the right architecture but ships
third-party weights, which this project does not use. The architecture is rebuilt and stage-1 trained
here. See [ADR-0004](adr/0004-drop-vgg16.md) and [CLAUDE.md](../CLAUDE.md) §1a.

**The descriptor MLP keeps its own path into fusion**, independent of the image CNN. It was carrying
most of this branch's real contribution — logP, TPSA and rotatable bonds are global properties the
GNN does not have easily, and they are why the XGBoost baseline is hard to beat. Losing them to an
image encoder would trade the most complementary signal for the most redundant.

**Honest expectation:** a rendered image is a picture of the graph the GNN already reads directly.
Expect this branch to be the most redundant of the three. It stays because the three-view comparison
is the thesis, not because it is expected to win.

> **Note on the fingerprint artefact.** `fingerprints.npy`, written in phase 1 as `[N, 1, 32, 64]`,
> is not deleted. Flattened, it is the XGBoost baseline's feature matrix and remains correct for it.
> What changed is that the CNN branch no longer reads it.

---

## 5. Fusion and trunk

| Property | Value |
|---|---|
| Concatenation | 256 (GNN) + 256 (LSTM) + 128 (image) + 64 (descriptors) = **704** |
| Per-sample gate | Linear(704 → **4**) → sigmoid, **logits zero-initialised** (`test_every_gate_starts_at_one_half`); "what does this molecule need" |
| Per-endpoint gate | sigmoid(Parameter(**4**)), input-independent (`test_global_gate_is_learned_and_input_independent`); "what does this endpoint depend on" |
| Path scaling | each path scaled by per-sample × per-endpoint, then branch dropout in training only (`test_branch_dropout_is_training_only`), never dropping every path (`test_branch_dropout_never_drops_every_path`) |
| Trunk | Linear(704 → 512) → GELU → Dropout(0.2) → Linear(512 → 256) → GELU |
| Output | `[B, 256]` |

**Four paths, not three.** The descriptor MLP is gated independently of the image CNN, so the gate
analysis can show an endpoint leaning on bulk physicochemical properties *without* that being
confounded with the image view. Collapsing them would make the most informative column of the
heatmap unreadable.

**Two gates, not one — changed 2026-12-26.** The earlier design had only the per-sample gate and
answered the per-endpoint question by averaging it. Measured over 30 `gnn_lstm` runs that gate did
not weight the paths, it *chose* one: values at 0.0 or 1.0 and almost nowhere between, with a
different branch winning per seed, and the GNN-winning seeds scoring better on 5 of 5 comparable
endpoints (p = 0.031). Averaging a bimodal variable reports a mean that describes no molecule in
the set, so the per-endpoint quantity is now learned as one. Two regularisers oppose the collapse:
a penalty on `log 2 − H(g)` (`test_penalty_is_zero_when_gates_sit_at_one_half`), and a `mean(z²)` logit
penalty — the latter because the entropy term's gradient vanishes at full saturation
(`test_entropy_gradient_vanishes_at_full_saturation`) and can prevent a collapse but not reverse
one (`test_logit_penalty_still_pulls_a_saturated_gate_back`). Both are
config knobs (`gate_entropy_weight`, `gate_logit_penalty`, `branch_dropout`); setting the first two
to 0 reproduces the pre-fix behaviour. See [23-MODEL-RESULTS](23-MODEL-RESULTS.md) for the
measurement and `src/admet/models/fusion.py` for the reasoning.

Gate values are stored per batch at evaluation time and summarised per endpoint into the run
record as a **distribution** — mean, p10/p50/p90, the fraction of molecules at each extreme, and
the saturation fraction that says whether the mean may be read at all (`test_a_bimodal_gate_is_not_summarised_as_its_mean`) — alongside the
per-endpoint gates. The mean is kept under the bare path name so records written before the change
stay comparable.

---

## 6. Prediction heads

| Property | Value |
|---|---|
| Head | `Linear(256 → 1)` per endpoint |
| Count | 22 — 9 regression, 13 classification |
| Regression loss | MSE on the standardised target, masked |
| Classification loss | BCEWithLogits, masked, `pos_weight` from training class balance |
| Masking | A row contributes loss only on heads for which it has a label |

```python
loss = 0.0
for i, head in enumerate(self.heads):
    m = mask[:, i]
    if m.any():
        loss = loss + criterion[i](preds[m, i], y[m, i])
loss = loss / mask.any(dim=0).sum()
```

**Single-task first.** Train one model per endpoint before attempting the 22-head joint model. It is
simpler to debug, it gives clean per-endpoint numbers, and it is what the ablation grid needs.
Joint multi-task training is a phase-5 experiment, justified only if it improves the small
endpoints.

---

## 7. Training defaults

| Property | Value |
|---|---|
| Optimiser | AdamW |
| Learning rate | 1e-3 (3e-4 for the LSTM branch) |
| Weight decay | 1e-5 |
| Scheduler | ReduceLROnPlateau, factor 0.5, patience 10, on validation metric |
| Batch size | 64 (32 for the largest graphs) |
| Max epochs | 300 |
| Early stopping | Patience 30, on validation metric |
| Gradient clipping | 1.0 |
| Precision | bf16 mixed where supported |
| Seeds | 0, 1, 2, 3, 4 |
| Stage-2 LR on stage-1 weights | 0.1× the from-scratch rate, encoders frozen for 2 epochs first |
| Seed ensembling | Average predictions across the 5 seeds for the released model |

**Seed ensembling is for the released model only.** The leaderboard comparison reports mean ± std
*across* seeds, per TDC's protocol ([06-EVALUATION](06-EVALUATION.md) §1); an ensembled number is not
comparable with it. Both are reported, labelled, and never mixed in one table.

---

## 8. Feasibility model — retrosynthesis seq2seq

Independent of everything above except the tokeniser.

| Property | Value |
|---|---|
| Task | One-step retrosynthesis: canonical product SMILES → reactant SMILES |
| Data | USPTO-50k, standard split |
| Encoder | 3-layer bidirectional LSTM, hidden 512 |
| Decoder | 3-layer LSTM with Luong attention, hidden 512 |
| Embedding | 256, shared vocabulary |
| Decoding | Beam search, width 10 |
| Metric | Top-1, top-3, top-5, top-10 exact match after canonicalisation |
| Feasibility rule | Molecule is flagged feasible if any top-k prediction decomposes into purchasable building blocks |

**Do not train this model to predict SAscore.** SAscore is a deterministic formula; predicting it
from the molecule is learning a calculator, which is the exact failure this rebuild exists to
correct. Compute SAscore directly and report it; give the LSTM the real task.

Be realistic about the result. Published top-1 accuracy on USPTO-50k for sequence models sits well
below what graph-based methods achieve, and a from-scratch LSTM will land lower still. Report it as
a feasibility *flag* with its measured accuracy stated, not as a synthesis planner.

---

## 9. Reporting layer — computed, not learned

| Quantity | Source | Meaning |
|---|---|---|
| QED | `rdkit.Chem.QED.qed` | Quantitative estimate of drug-likeness, 0–1 |
| Lipinski violations | RDKit descriptors | Count of rule-of-five breaches, 0–4 |
| SAscore | `sascorer.calculateScore` | Synthetic accessibility, 1 (easy) – 10 (hard) |
| MolWt, LogP, TPSA, HBD, HBA | RDKit | Physicochemical context |

These are **computed and displayed**. They are never targets and never predictions.

---

## 10. Applicability domain

For any prediction, and **separately for every endpoint**, compute the maximum Tanimoto similarity
between the query molecule's ECFP4 fingerprint and that endpoint's own training fold. Below that
endpoint's calibrated threshold, return the prediction banded `out` rather than as a confident
number.

The threshold is **not** a shared constant. It is the 5th percentile of the endpoint's own
leave-one-out nearest-neighbour similarity distribution, computed once at export time and written
into the model card. Twenty-two training sets spanning 475 to 13,130 compounds do not share a
cutoff — [ADR-0010](adr/0010-per-endpoint-applicability-domain.md).

Cheap to implement — a few seconds of ECFP4 Tanimoto per endpoint, once — and it separates serious
work from a student project. It is also a *weak* signal, and must be reported as one: distance to
training data correlates with error far less well than people assume, and ensemble variance beats
it. See [15-SCOPE-AND-LIMITS](15-SCOPE-AND-LIMITS.md) §3.
