# ADR-0003 — TDC ADMET benchmark group as the sole ADMET data source

**Status:** Accepted · **Date:** 2026-12-23

## Amendment, 2026-12-25 — scope widened

TDC's 22-dataset benchmark group **remains the sole source of evaluation data**, and that part of
this decision is unchanged and load-bearing. Auxiliary *training* data is now also drawn from the
rest of TDC's ADMET collection (41 datasets), Polaris, PharmaBench and the bioassay sets.

Every auxiliary source is InChIKey-filtered against the 22 test splits before use, enforced by a
pipeline assertion that halts the run. See [04-DATA](../04-DATA.md) §2 and §3, and CLAUDE.md §1b.

## Context

The original implementation used `drugbank_approved.csv`, which carries no ADMET labels. Labels were
therefore synthesised from RDKit descriptors, which invalidated the entire result. The write-up also
named ChEMBL, ZINC, PDBbind, Reaxys, Tox21, PubChem and others, without a stated selection rule.

## Decision

All ADMET labels come from the Therapeutics Data Commons ADMET benchmark group: 22 datasets, with
TDC's official splits and its own evaluator. No other source supplies an ADMET label.

## Rationale

It solves three problems at once. The labels are real measurements from published assays, which
removes any temptation to generate them. The splits are official and scaffold-based, so results are
comparable with a public leaderboard — the only way to know whether a number is any good. And it is
a `pip install` with no scraping, no licensing and no curation work.

Using TDC's own `group.evaluate()` also removes a subtle failure mode: implementing a metric
slightly differently from the leaderboard and comparing numbers that are not comparable.

## Consequences

- Dataset sizes are fixed and small; fifteen of the 22 have under 2,000 compounds. This constrains
  model capacity and makes the tree baseline a serious competitor.
- The protocol is fixed: five seeds, official splits, specified metric per dataset. No deviation.
- ChEMBL and ZINC remain available for optional self-supervised pretraining, where no labels are
  involved.
- USPTO-50k remains the source for the feasibility track, which is a different task.
- If TDC changes a dataset between versions, results shift; the package version is pinned and
  recorded per run.

## Alternatives rejected

- **Assembling datasets from ChEMBL directly** — more curation work, no comparability, and a large
  surface for exactly the labelling errors this decision exists to prevent.
- **MoleculeNet** — overlapping and still widely used, but its splits are less consistently applied
  and its leaderboard is less active.
