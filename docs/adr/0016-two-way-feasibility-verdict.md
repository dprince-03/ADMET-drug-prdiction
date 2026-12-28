# ADR-0016 — The feasibility verdict ships two-way, not three

**Status:** Accepted · **Date:** 2026-12-28 · Amends [13-FEASIBILITY §6](../13-FEASIBILITY.md) · Follows [ADR-0015](0015-canonical-uspto-split-and-section-1b-scope.md)

**Decision.** With no building-block catalogue supplied — the shipping configuration — `score_beam`
returns **`route_proposed`** or **`unknown`**. The three-way `feasible` / `one_step_short` /
`unknown` grading is preserved and returned **only when a catalogue is actually supplied**.

## Why: one bucket was dead and another was lying

[13-FEASIBILITY §6](../13-FEASIBILITY.md) specifies three outcomes. Measured on 2026-12-28 over
4,907 canonical test products:

| verdict | count | share |
|---|---:|---:|
| `feasible` | 9 | 0.18% |
| `one_step_short` | 4,885 | 99.55% |
| `unknown` | 13 | 0.26% |

Both problems are visible in that table.

**`feasible` is unreachable, and not because of the model.** The bucket requires every fragment of
a candidate to be in the catalogue, which is a property of the catalogue as much as of the
prediction. Separating the two needs no model at all — score the **recorded** reactants, the
known-correct answer, and see whether they would qualify. Measured by
`ml/scripts/catalogue_ceiling.py` (`test_a_catalogue_that_misses_the_truth_is_unreachable`):

| | |
|---|---:|
| catalogue size | 249,413 molecules |
| true reactant **fragments** in it | 6 of 3,415 (0.2%) |
| true reactant **sets** wholly in it | **0 of 2,000 (0.0%)** |

A perfect prediction is bucketed `one_step_short` in 2,000 cases out of 2,000. The ceiling is the
catalogue's and no model can raise it.

The cause is a category error in the stand-in, which `from_zinc_corpus` announces on load: the
corpus is **ZINC-250k from `chemical_vae`**, a drug-like subset curated for generative modelling —
molecules you would *assay*. A reagent catalogue holds the simple material you build *from*: Boc
anhydride, aryl halides, amines. Different chemical space, and the overlap measurement is how
different.

**`one_step_short` was asserting a check that never ran.** Its caveat read: *"at least one is not a
catalogued building block, so a further step would be needed."* With no catalogue, nothing was
checked against anything. That sentence went to 4,885 of 4,907 products as a claim about
purchasability that no code had evaluated. This is the more serious of the two defects, because a
dead bucket is merely useless whereas a mislabelled one is wrong.

## What `route_proposed` claims, and what it does not

> One retrosynthetic step only. Every proposed reactant parses as a real molecule and the model was
> confident, but no purchasability check was performed — whether these are in stock is not known.

That is a real, honestly-describable signal and it is the one the system actually computes: the
decoder produced a chemically valid disconnection it was confident in. It makes no claim about
availability, because none was measured.

`unknown` is unchanged and still means what §6 says — an honest absence of an answer, not a
judgement that the molecule is hard to make.

## Why not obtain a catalogue instead

Checked before deciding, and bounded deliberately. ZINC20 is reported to contain in-stock
purchasable compounds and building blocks, free for research. But a **free in-stock catalogue with
verifiable provenance could not be confirmed**: the ZINC-22 web download caps at 100,000 molecules
with bulk retrieval requiring a separate interface, the current subset naming could not be
established, and the one concrete building-block subset located (`zbb-now`, ~506,673 molecules)
sits on a page last updated in **2013**. A commercial catalogue brings its own provenance chain and
licence position — the same work ADR-0014 records for MiniMol's weights, for a component that is
not the thesis.

So the asymmetry decided it: **relabelling costs an afternoon; a catalogue with its own provenance
chain does not.** Shipping an honest two-way verdict now is strictly better than shipping a
three-way verdict with one bucket dead and another mislabelled while a catalogue is sourced.

This is not a decision that the three-way grading is wrong. The code path is intact and tested
(`test_with_a_catalogue_the_three_way_distinction_is_preserved`); supply a catalogue and the
distinction returns. It is a decision about what may be *reported* when nothing has been checked.

## One distinction the implementation turns on

`building_blocks is None` selects the two-way verdict — **not** `if catalogue`. An empty
`frozenset()` is a catalogue that was supplied and checked, and "nothing is stocked" honestly
supports `one_step_short`. Truthiness collapses the two, because `catalogue = building_blocks or
frozenset()` makes an absent catalogue indistinguishable from an empty one. The first
implementation of this ADR used truthiness and silently changed the meaning of an explicitly empty
catalogue; a pre-existing test caught it
(`test_building_blocks_decide_feasible_versus_one_step_short`).

## Consequence for the committed results

`ml/results/feasibility_topk.parquet` predates this change. In the rows with `catalogue: None`, the
`verdict_one_step_short` column holds what is now `route_proposed`. The **counts are unaffected** —
only the label changed — so the rows are not re-run, and this note is the mapping.

## Alternatives rejected

| Option | Why not |
|---|---|
| Keep three-way and report `feasible: 0` | Reports a dead bucket as a measurement, and keeps a caveat asserting an unperformed check. |
| Source a commercial catalogue first | Unbounded provenance and licence work for a non-thesis component, blocking an afternoon's fix. |
| Drop the catalogue code entirely | The grading is correct and tested; the defect is reporting it when nothing was checked. |
| Rename `one_step_short` globally | Would lose the genuine three-way meaning that returns the moment a catalogue is supplied. |
