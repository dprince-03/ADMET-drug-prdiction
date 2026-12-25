# ADR-0010 — Applicability domain is per endpoint, graded, and threshold-calibrated per training set

**Status:** Accepted · **Date:** 2026-12-24 · **Amends** [10-SERVING](../10-SERVING.md) §3, [15-SCOPE-AND-LIMITS](../15-SCOPE-AND-LIMITS.md) §3, [05-MODELS](../05-MODELS.md) §10, [14-MODEL-ARTIFACTS](../14-MODEL-ARTIFACTS.md) §6

## Context

The documentation specified a single applicability block per prediction:

```json
"applicability": { "max_tanimoto_to_train": 0.78, "in_domain": true }
```

One similarity number and one boolean, covering all 22 ADMET predictions, with a fixed Tanimoto
threshold of 0.3.

That shape does not fit the architecture. [ADR-0007](0007-single-task-before-multitask.md) trains
**one model per endpoint**, on 22 different training sets drawn from different assays with almost
no compound overlap, ranging from 475 compounds (DILI) to 13,130 (CYP2D6 inhibition). A molecule
can sit comfortably inside the CYP2D6 training distribution and far outside DILI's. A single flag
cannot express that, while [15-SCOPE-AND-LIMITS](../15-SCOPE-AND-LIMITS.md) §7 simultaneously
insists that reliability "varies sharply by endpoint".

## Decision

Three changes.

**1. Applicability is reported per endpoint.** Each entry in the `admet` block carries its own
applicability object. A roll-up summary stays at the top level so the interface can show one banner
without iterating 22 entries, but the authoritative figure is per endpoint.

**2. Each endpoint's threshold is calibrated from its own training set,** not fixed at 0.3. The
threshold is the 5th percentile of the leave-one-out nearest-neighbour ECFP4 similarity
distribution *within that endpoint's training fold* — the similarity below which only 5% of
training molecules fall. It is computed at export time and recorded per endpoint in the model card.

**3. The verdict is a graded band, not a boolean.** `in` / `edge` / `out`, replacing
`in_domain: true|false`.

## Rationale

**Why per endpoint.** The OECD validation guidance defines the applicability domain as the response
and chemical-structure space in which *a model* predicts with a given reliability, and states that
this "does not imply that a given model should only be associated with a single applicability
domain". There are 22 models here, so there are 22 domains. The global alternative — maximum
similarity against the union of all 22 training sets — is optimistic in precisely the wrong
direction: a molecule close to the 13,130-compound CYP set would read as in-domain even on
endpoints whose training data contains nothing like it, which is the one reading that could cause
harm.

The schema cost is paid now or never. Adding per-endpoint applicability later changes the response
shape, which is a MAJOR release bump under [14-MODEL-ARTIFACTS](../14-MODEL-ARTIFACTS.md) §5.
`backend/openapi.yaml` does not exist yet, so there is nothing to migrate.

**Why a calibrated threshold instead of 0.3.** 0.30 is a widely repeated convention rather than a
validated cutoff. A 2026 benchmark of three modern ADMET predictors on natural products treats it
as "the conventional cutoff" while noting it "was not calibrated to any of those platforms", and
reports that at 0.30 the nearest-neighbour split *did not separate well-predicted from
poorly-predicted compounds*. Published cutoffs in current use span 0.25–0.40, and work that derives
the threshold from the training set's own distribution finds the result sensitive to the choice. A
fixed number applied identically to a 475-row and a 13,130-row dataset asserts a comparability that
does not exist; a percentile of each endpoint's own distribution does not.

**Why a band instead of a boolean, and why the interface must undersell it.** The evidence that
fingerprint distance predicts error is weak:

| Source | Correlation of similarity-based AD with prediction error |
|---|---|
| OpenADMET, 9 ADMET endpoints, 5-member ChemProp ensembles | Best metric per endpoint ρ < 0.6; top-5 Tanimoto never wins outright |
| Metal–ligand selectivity study, 23 criteria | Rank correlation +0.125 ± 0.076; fingerprint NN variants showed a *negative* mean association with error |
| arXiv 2411.00920, 8 AD methods × 7 models × 5 datasets | Model standard deviation best (63.1% coverage); leverage, kappa, gamma and cosine distance all trailed it |

The same sources describe the domain transition as "typically soft", not a hard boundary.
`in_domain: true` claims a crispness the measure cannot support, and an interface that presents it
as a reliability guarantee would be over-claiming of exactly the kind this rebuild exists to
correct ([12-RISKS](../12-RISKS.md) R-11). The band is therefore presented as a coarse structural
distance check with its method named, not as a confidence interval.

## Consequences

- Each endpoint's export computes one extra similarity distribution over its own training fold.
  Cheap: a few seconds of ECFP4 Tanimoto per endpoint, once, at export time.
- The model card gains a per-endpoint `applicability` entry carrying the calibrated threshold and
  the percentile rule used, so a stored prediction stays interpretable.
- `admet.<endpoint>.applicability` is authoritative; the top-level block is a roll-up
  (`worst_band`, `endpoints_out_of_domain`, `method`) and is explicitly documented as such.
- The frontend renders the per-endpoint band in the results table and the roll-up in the banner.
- FR-19 is restated: the flag is computed per endpoint, not once per molecule.
- This does **not** introduce uncertainty estimation. Ensemble variance outperformed every distance
  measure in both studies above, and [15-SCOPE-AND-LIMITS](../15-SCOPE-AND-LIMITS.md) §10 already
  lists deep ensembles and conformal prediction as the named future work. See the open question
  below.

## Open question, recorded rather than decided

Both studies found **model-intrinsic uncertainty beat every distance-based measure**: ensemble
standard deviation won outright in arXiv 2411.00920, and a Bayesian network using its own
confidence reached 0.88 AUC against 0.45 for the best distance metric.

This project already trains **five seeds per endpoint** for the ablation grid. Five checkpoints is
an ensemble, and the per-prediction standard deviation across them would be the better reliability
signal at close to zero additional training cost. But
[14-MODEL-ARTIFACTS](../14-MODEL-ARTIFACTS.md) §4 prunes to the median seed once a sweep completes,
and a release promotes one checkpoint per endpoint — which discards exactly the thing that would be
most useful.

Retaining all five seeds for *released* endpoints would cost roughly 5× the release weight budget
(~100 MB for the ADMET models) and 5× inference time per prediction. Whether that trade is worth
making is a decision for the phase-6 gate, not for this ADR, and it is noted here so it is not
rediscovered later.

## Alternatives rejected

- **Global domain against the union of all 22 training sets** — the documented shape. Cheapest, and
  wrong in the direction that matters: it would mark a molecule in-domain on endpoints that have
  never seen anything like it.
- **Global flag with per-endpoint overrides only where they disagree** — strictly more complex than
  computing all 22, which is already cheap, for no benefit.
- **Keeping the fixed 0.3 threshold but reporting it per endpoint** — half the fix. The threshold is
  the part that is uncalibrated.
- **Shipping ensemble uncertainty now instead** — the better measure, but it changes the retention
  policy, the release contents and the inference cost together, and the ablation grid that would
  supply the seeds has not been run yet. Recorded as the open question above.

## Sources

- OECD, *Guidance Document on the Validation of (Q)SAR Models*, ENV/JM/MONO(2007)2, and the 2023
  *(Q)SAR Assessment Framework* — definition of the applicability domain and the explicit statement
  that one model need not have a single domain.
- *Benchmarking the mutual agreement and experimental Caco-2 accuracy of three modern ADMET
  predictors across natural products*, J. Cheminformatics (2026) — 0.30 as an uncalibrated
  convention that failed to separate well- from poorly-predicted compounds.
- OpenADMET, *Applicability Domain: How to know when your model is actually relevant* (2026-09-01) —
  nine endpoints, ensemble uncertainty vs top-5 Tanimoto, ρ < 0.6 ceiling, soft transition.
- Khurshid, Loganathan & Duvinage, *Comparative Evaluation of Applicability Domain Definition
  Methods for Regression Models*, arXiv:2411.00920 — 8 methods × 7 models × 5 datasets; model
  standard deviation best. Note: benchmarked on UCI tabular data, not molecules.
- *Defining a novel k-nearest neighbours approach to assess the applicability domain of a QSAR
  model*, J. Cheminformatics 5:27 — dataset diversity changes which measure is informative.

---

## Implementation note, 2026-12-25 — measured, with a caveat the decision did not anticipate

Implemented in `ml/src/admet/eval/applicability.py`. Thresholds are percentiles of each training
fold's own nearest-neighbour similarity distribution: the 50th gives the `in` floor, the 10th the
`out` ceiling.

The decision's central claim holds. Measured on seed 0:

| Endpoint | n_train | `in` ≥ | `out` < |
|---|---:|---:|---:|
| dili | 327 | 0.345 | 0.203 |
| caco2_wang | 625 | 0.686 | 0.262 |
| cyp3a4_veith | 8,574 | 0.543 | 0.350 |

A fixed global threshold would have been wrong for all three. `caco2_wang` is a tight,
congeneric-looking set where 0.686 is ordinary; `dili` is chemically diverse, and the same
similarity there is unusually close.

**But the diverse endpoints expose a weakness.** A C20 linear alkane — not a drug, not remotely
like anything in a hepatotoxicity set — scores max Tanimoto 0.348 against DILI's training fold,
which clears DILI's `in` floor of 0.345. DILI's own members are so dissimilar from one another
that a median-nearest-neighbour floor admits nearly anything.

So for small, diverse endpoints the `in` band means "no further from the training set than its
members are from each other", which is a much weaker statement than "inside the applicability
domain", and on DILI it is close to vacuous. Two consequences, neither of them resolved here:

- The **similarity number must be shown**, not just the band. ADR-0010 already required this; it
  matters more than the decision realised, because on these endpoints the number carries nearly
  all the information and the band carries little.
- A **floor** on the `in` threshold, or a second criterion that is not similarity-based, is
  probably needed. Not added yet: picking a floor without evidence would replace a measured bad
  threshold with an invented one. It is recorded as open.

Verified by `ml/tests/test_applicability.py`, including that a congeneric set calibrates tighter
than a diverse one, and that self-similarity is excluded — leaving it in would set every
endpoint's threshold to 1.0.
