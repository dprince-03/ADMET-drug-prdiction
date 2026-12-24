# 15 — Scope and limits

What the system can be used for, what it cannot, and what may honestly be claimed about it. This
is the section an examiner looks for and the one most projects omit.

---

## 1. Positioning, in one sentence

A **triage tool**: good for ranking ten thousand candidate molecules down to the hundred worth
testing in a lab. Not for deciding that any single molecule is safe.

---

## 2. It works on molecules that do not exist yet

The model performs no lookup. It reads structure and computes, so it has no notion of whether a
molecule is approved, published, catalogued or synthesised for the first time this morning. Any
valid SMILES string produces a full profile.

This is the point of a structure–activity model: it learns the relationship between what a
molecule *is* and how it *behaves*, rather than memorising a table of known drugs.

| Input | Works? |
|---|---|
| An approved drug | Yes |
| A compound from ChEMBL the model never trained on | Yes |
| A molecule drawn this morning, in no database | Yes |
| A molecule the chemist has not yet synthesised | Yes — structure is all that is needed |
| A compound name rather than a structure | No. SMILES or nothing. |

---

## 3. The real limit is similarity, not novelty

Novelty is fine. **Distance from the training distribution is not.**

Each endpoint was learned from between 475 and 13,130 compounds, concentrated in well-studied,
drug-like chemical space. A new molecule resembling that space is predicted about as well as the
test metrics report. A new molecule unlike anything in training still receives a confident number,
and that number may be badly wrong. Neural networks extrapolate silently; they do not know what
they have not seen.

The applicability-domain flag exists for exactly this. For every prediction, **and separately for
each of the 22 endpoints**, the system computes the maximum Tanimoto similarity between the query's
ECFP4 fingerprint and that endpoint's own training fold:

| Band | Condition | Interpretation | Behaviour |
|---|---|---|---|
| `in` | ≥ 2× the endpoint's threshold | Close analogue of training data | Predict normally |
| `edge` | between 1× and 2× the threshold | Related chemistry | Predict, note reduced confidence |
| `out` | below the endpoint's threshold | Outside the domain | Predict, flag prominently |

**The threshold is per endpoint and calibrated, not fixed at 0.3.** It is the 5th percentile of the
leave-one-out nearest-neighbour similarity distribution within that endpoint's training fold — the
similarity below which only 5% of its own training molecules fall. A 475-compound set and a
13,130-compound set do not share a cutoff, and applying one to both asserts a comparability that
does not exist. Each endpoint's threshold is recorded in the model card and travels with any result
that depends on it. The reasoning, and the literature, are in
[ADR-0010](adr/0010-per-endpoint-applicability-domain.md).

**How much weight this flag carries, stated plainly.** Fingerprint distance is a *coarse structural
check, not a confidence interval.* Published evaluations put the rank correlation between
nearest-neighbour similarity and actual prediction error well below 0.6, and in one study at
0.125 ± 0.076; the widely used 0.30 cutoff has been shown to fail to separate well-predicted from
poorly-predicted compounds on at least one ADMET benchmark. Model-intrinsic uncertainty — ensemble
variance — outperforms every distance measure tested. The band therefore tells you *this molecule
is structurally unlike what the model learned from*, which is worth knowing and is not the same
claim as *this prediction is wrong*. The interface says so in those terms, and an `in` band is
never presented as validation.

**The uncomfortable part, stated plainly in the write-up:** novel chemistry is simultaneously where
ADMET prediction is least reliable and where it is most wanted. That is a limitation of the field,
not of this implementation, and no published model solves it.

---

## 4. What a SMILES string cannot contain

Some things are invisible to any structure-only model, however well trained. These are not
accuracy problems; they are category problems.

| Not predictable from structure | Why |
|---|---|
| Formulation effects | Tablet, capsule, suspension — not in the molecule |
| Salt and co-crystal form | Changes solubility and absorption; same parent structure |
| Dose and dosing schedule | Not a property of the compound |
| Polymorphism | Crystal packing, same SMILES |
| Route of administration | Oral, IV, topical all behave differently |
| Patient variability | Age, genetics, co-medication, disease state |
| Excipient interactions | Nothing to do with the active molecule |

If someone asks why the model's bioavailability prediction disagrees with a clinical observation,
the answer is frequently in this table rather than in the model.

---

## 5. Molecules the system cannot handle at all

| Out of scope | Reason |
|---|---|
| Biologics — antibodies, proteins, peptides above ~50 residues | Different modality; the training data is small molecules only |
| Nucleic acid therapeutics | Same |
| Mixtures and formulations | One structure per prediction |
| Inorganics and most organometallics | Poorly represented in training; featurisers may not even parse them |
| Anything RDKit cannot sanitise | Rejected at input with a clear error, not silently guessed |

Unusual-but-valid small molecules — macrocycles, PROTACs, highly fluorinated compounds, natural
products with dense stereochemistry — will parse and will predict, but they sit far from the
training distribution and should be expected to trip the domain flag.

---

## 6. Feasibility has a tighter boundary

The retrosynthesis model knows reactions recorded in US patents. Its limits:

- **One step only.** It proposes immediate precursors, not a route. A molecule four steps from
  purchasable material will not be recognised as makeable.
- **Known reaction types only.** Genuinely new chemistry returns `unknown`, which is the honest
  answer and the reason there are three verdicts rather than two.
- **No conditions, yields or scale.** It says what might react, not whether it works at 50 grams.
- **Accuracy is modest and stated.** Top-1 accuracy travels with every response. A verdict without
  its accuracy invites a coin-flip to be read as a fact.

`unknown` must never be rendered as "cannot be made". It means the model produced nothing
chemically valid, and that is a statement about the model.

---

## 7. Reliability varies sharply by endpoint

A single headline metric would hide this. DILI trains on 475 compounds; CYP2D6 inhibition on
13,130. Predictions from the first are far shakier than from the second, and the interface says so
by carrying each endpoint's test metric beside its prediction.

Three consequences:

1. Never present the 22 numbers as equally trustworthy.
2. A prediction's error bar matters more than its value when the training set is small.
3. Where the XGBoost baseline beats the neural model on an endpoint, the reported figure is the
   baseline's. Shipping the weaker model because it is the interesting one would be dishonest.

---

## 8. Appropriate and inappropriate use

| Appropriate | Inappropriate |
|---|---|
| Ranking a candidate library to choose what to assay | Concluding a compound is safe |
| Flagging likely hERG or toxicity risk early | Replacing any experimental measurement |
| Comparing analogues within one chemical series | Comparing across wildly different chemotypes |
| Deciding which of 50 compounds to make first | Regulatory submission or any clinical claim |
| Teaching, demonstration and portfolio work | Advising a patient or prescriber |

Every API response carries `"disclaimer": "Research use only. Not clinical guidance."` and the UI
shows it. This is not legal boilerplate — a page that outputs toxicity numbers invites misreading,
and the disclaimer is the cheapest correction available.

---

## 9. What may be claimed in the write-up

**Supportable:**

- Three molecular representations were fused and their individual contributions isolated by ablation.
- Learned gate weights indicate which representation each ADMET endpoint depends on.
- Performance is reported against a published benchmark under its official protocol, across five
  seeds, beside a tuned gradient-boosted-tree control.
- A one-step feasibility signal was built and its accuracy measured, including its invalid-output rate.

**Not supportable, and not to be written:**

- That the model "accurately predicts ADMET properties" without naming the endpoint and the metric.
- That it "accelerates drug discovery" — no such study was run.
- Any claim of experimental or clinical validation. None was performed.
- That deep learning outperformed classical methods, unless the ablation grid actually shows it on
  the endpoints named.
- Any aggregate accuracy figure across the 22 endpoints. They use four different metrics and are
  not averageable.

The 2024 abstract claimed "high predictive performance" and "significant improvements over
traditional methods" on the strength of a model that reproduced RDKit descriptors. The specificity
required above is the correction.

---

## 10. What would lift each limit

Useful as a future-work section, and more credible than "expand the dataset".

| Limit | What would actually be needed |
|---|---|
| Narrow applicability domain | Self-supervised pretraining on ChEMBL or ZINC; conformal prediction for calibrated intervals |
| Small per-endpoint datasets | Multi-task training across all 22 heads, measured against the single-task numbers already collected |
| No uncertainty estimate | Deep ensembles or Monte Carlo dropout, giving a per-prediction interval rather than a point |
| One-step feasibility only | Multi-step search over the one-step model with a purchasable-block stopping rule |
| No experimental validation | A collaboration with a lab, and a prospective test on compounds the model has never seen |
| Formulation and dose blindness | A different problem entirely, requiring data this project does not have |

---

## 11. The standing rule

When a prediction is shown, three things travel with it: the **endpoint's test metric**, the
**applicability flag**, and the **disclaimer**. A number without its uncertainty is the most
misleading thing this system can produce, and it is also the easiest to prevent.
