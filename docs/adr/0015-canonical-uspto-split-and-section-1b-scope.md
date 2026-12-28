# ADR-0015 — The canonical USPTO-50k partition, and the limit of §1b's reach

**Status:** Accepted · **Date:** 2026-12-28 · Relates to [09-EXPERIMENT-PROTOCOL](../09-EXPERIMENT-PROTOCOL.md), [13-FEASIBILITY](../13-FEASIBILITY.md)

Two decisions, taken together because the first changes the second's inputs.

---

## 1. Adopt the canonical partition for the feasibility model

**Decision.** `admet.feasibility.data.load_uspto` defaults to `split_rule="canonical"`, which
reproduces the partition published USPTO-50k top-k numbers are measured on. The project's own
`product_hash` rule is kept as the other option, and **both numbers are reported**.

### Why, and why it is unlike comparison A

The ADMET benchmark table declares a protocol *mismatch* rather than fixing it (see
[23-MODEL-RESULTS](../23-MODEL-RESULTS.md)): our single untuned model against MiniMol's tuned
5-fold ensemble differs in three ways at once — ensembling, a ~18-configuration sweep, and a 2–8×
wider head — so repairing one leaves a comparison that *looks* matched and is not.

Here the partition is the **only** difference. Fixing it makes the comparison genuinely valid
rather than partially valid, which is why the same reasoning produces the opposite decision.

### It needed no download, and the provenance is a paper

The old docstring said the retrosim distribution "carries no split column". That is true and it is
not load-bearing: **retrosim computes the split deterministically**, so it can be reproduced.

- GLN (Dai et al., NeurIPS 2019, arXiv:2001.01408) states, verbatim: *"We use exactly the same
  training/validation/test splits as Coley et al. [8], which contain 80%/10%/10% of the total 50k
  reactions."* Coley et al. is the retrosim paper — the distribution this project already pins by
  SHA-256.
- retrosim's `get_data.py` calls `split_data_df(data)` from `__main__` with no arguments, so
  `shuffle=False`. No seed is set and nothing is shuffled. Walk `sorted(unique(class))`, take each
  class's rows in file order, cut at `int(0.8*N)` and `int(0.9*N)` per class.

**The benchmark's reproducibility rests on one unexercised default argument.** Had that call
passed `shuffle=True, seed=None`, the partition would have been seeded from `int(time.time())`,
and no published USPTO-50k number could ever be reproduced from the file. It is reproducible by
luck, not by design.

### How the reproduction was verified, and a correction to how it was first claimed

First claim: the reproduction matched the per-split sizes 40008/5001/5007. That check was weak,
and the weakness is worth recording rather than quietly fixing — **those three integers entered
this repository from the agent's own prior knowledge**, corroborated only by an unattributed
third-party mirror. A reproduction agreeing with a number nobody sourced is the
`bioavailability_ma` failure in miniature. Equal counts are also, separately, *consistent with*
identical membership without establishing it.

So `ml/scripts/verify_canonical_split.py` diffs the row **sets** against a published split file
(uta-smile/RetroXpert@canonical_product, retrieved 2026-12-28, per-file SHA-256 in
`ml/results/canonical_split_verification.json`). A raw `rxn_smiles` diff reports a cosmetic
difference — that branch rewrites the SMILES, so nearly every string differs — so the comparison
runs on atom-mapping-stripped, canonicalised `(product, reactants)` pairs, the form the model
trains on.

| split | reproduced | published | ours-only | theirs-only |
|---|---:|---:|---:|---:|
| train | 39,803 | 39,803 | 0 | 0 |
| valid | 4,995 | 4,995 | 0 | 0 |
| test | 5,005 | 5,005 | 0 | 0 |

The GLN paper independently reports the same sizes, so the integers now have a published source
too. The published file is used for that comparison only; it is not committed and nothing in the
pipeline reads it.

### The cost, which is not hidden

The canonical rule keys on the reaction row, so it does **not** guarantee a product appears in one
split only — the property `product_hash` was built to give. Measured on the rebuilt corpus: **20
test products (0.40% of 4,939 distinct) also appear in train**, against zero before.

Adopting the partition makes the comparison valid. It does not make the number cleaner. What keeps
it like-for-like is that published baselines are measured on the same partition and carry the same
overlap. Accordingly the overlap is a logged measurement under `canonical` and stays a hard raise
under `product_hash`, where it genuinely cannot occur.

### Consequence: the previous checkpoint was unusable, not merely stale

79.8% of the canonical test set (3,940 of 4,939 products) was in the `product_hash` model's
training data. Evaluating the old checkpoint on the new split was not an option, so the retrain
was forced rather than chosen. The old checkpoint remains valid on the partition it was trained
for, and is reported there.

---

## 2. §1b is not applied as a retrain mandate here

**Decision.** The feasibility contamination check halts the run (exit 13), and the remedy is
**exclusion from reported statistics**, not dropping rows and retraining.

### What fired

| direction | exact InChIKey | connectivity layer |
|---|---:|---:|
| USPTO test products vs USPTO **train** products | 20 | 33 |
| Retro **train** products vs the 22 ADMET test splits | 74 | 90 skeletons / 114 molecules |

Direction 1's 33 products are excluded from the reported top-k: the model has seen the answer, so
top-k over them is recall. Direction 2's 114 ADMET test molecules are excluded from reported
feasibility statistics.

> The 90 and the 114 are not inconsistent. 90 counts distinct *connectivity skeletons* in the
> intersection; 114 counts the distinct *full InChIKeys* that match one, since several
> stereoisomers or salt forms share a skeleton. An earlier version of the script reported "164" by
> unioning the two key spaces — a number that denotes nothing, since a full key has three blocks
> and a skeleton key has one.

### Why the strict §1b remedy does not apply

§1b says a pipeline that fails this **halts**, and that overlapping auxiliary rows are dropped
before training. That rule exists to stop **label leakage into a reported metric**.

Here there is no shared label and no shared weights. The retro model and the ADMET models have
neither in common, so:

- no ADMET property label leaks — the retro target is a reactant SMILES, not an ADMET endpoint;
- top-k is unaffected by direction 2, because top-k is measured on USPTO test products and not on
  ADMET molecules.

What *is* spoiled is any statistic computed over ADMET test molecules' verdicts. Exclusion fixes
exactly that. Reading §1b as a retrain mandate would spend a retrain to repair 0.5% of a statistic
that carries no label at all — **applying the rule past its purpose, the same error as reading the
global-gate criterion as a per-endpoint requirement.**

This is stated rather than left implicit, so that the retrain option does not read as the rigorous
choice that was passed over. It is not more rigorous; it is differently targeted, at a defect that
is not present.

### The verdicts are still served

Refusing a verdict for those 114 molecules would remove working functionality and fix nothing: a
memorised correct route is still a correct answer to "can this be made". They are served and
flagged `route_in_training_data`, so a reader can discount them without the system pretending it
cannot answer.

---

## Alternatives rejected

| Option | Why not |
|---|---|
| Keep `product_hash` only and declare the mismatch | The partition is the single difference; declaring a mismatch that can be *removed* is weaker than removing it, and the ADMET external comparison is already weak by construction. |
| Download a split file and use it directly | A split file in a repository is an artefact with no provenance. Reproducing from the pinned CSV and diffing against the file is strictly stronger, and the file stays a check rather than a dependency. |
| Drop `product_hash` once canonical worked | The leakage-free number has no published comparator but it bounds the overlap's effect. Reporting both is what makes the 0.40% overlap's cost measurable instead of arguable. |
| Drop the overlapping reactions and retrain (strict §1b) | Applies the rule past its purpose; see above. |
| Refuse verdicts for contaminated molecules at serve time | Removes working functionality, fixes no statistic. |
