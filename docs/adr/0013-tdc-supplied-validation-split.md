# ADR-0013 — The validation split is TDC's own, uneven fractions included

**Status:** Accepted · **Date:** 2026-12-25 · **Amends** [09-EXPERIMENT-PROTOCOL](../09-EXPERIMENT-PROTOCOL.md) §3, [04-DATA](../04-DATA.md) §6 · **Supersedes** the `val_split: scaffold` default in `ml/configs/data.yaml`

## Context

Phase 1 carved its own validation set: a Bemis–Murcko scaffold split of `train_val`, holding out
`val_fraction: 0.1`, seeded per run. That was written before checking whether TDC supplies a
validation split of its own.

It does. `admet_group.get_train_valid_split(seed=..., benchmark=...)` returns a train/validation
partition, produced with the split method each benchmark declares for itself, and it is the split
the published leaderboard entries were produced against.

Measured on the fetched data:

| Benchmark | TDC train | TDC valid | realised valid fraction |
|---|---|---|---|
| `caco2_wang` | 637 | 91 | 0.125 |
| `solubility_aqsoldb` | 6,232 | 1,753 | **0.220** |

Two things are visible there. The target hold-out is 0.125, not the 0.1 phase 1 used. And the
realised fraction is **not 0.125 everywhere** — scaffold splitting assigns whole scaffold groups, so
a dataset with large groups overshoots. `solubility_aqsoldb` lands on 0.220.

The second fact is the one that invited a mistake. A 22% validation set looks like a bug, and the
reflex is to "fix" it to 12.5%.

## Decision

**Use `get_train_valid_split` exactly as supplied, per seed, per benchmark, and reproduce the uneven
fractions rather than correcting them.**

- `configs/data.yaml` sets `val_split: tdc`. `val_fraction: 0.125` is recorded as a *fallback only*,
  used for datasets outside the benchmark group, and is explicitly not the protocol.
- `admet.data.splits.tdc_train_valid_split` maps TDC's partition onto our cleaned rows via
  `smiles_raw`, and raises if any cleaned row lands in neither side — so a mapping failure is loud
  rather than a silently shrunken fold.
- `scaffold_split` stays in the module for datasets outside the group. It is not used for the 22.

## Consequences

**What this costs.** Validation sets of uneven size, one of them 22% of `train_val`. Less training
data than a 12.5% split would give on those endpoints. A reviewer will ask about it, which is why
the fractions are recorded here and in the config comment.

**What it buys.** The only thing that makes a leaderboard comparison mean anything: our numbers and
the published numbers describe the same partition of the same molecules. CLAUDE.md §2 settles this
without needing a judgement call — *"Do not substitute your own split, your own metric, or a
different train/test ratio, however reasonable it seems."* A locally carved 0.125 split would be
reasonable, and would still be a different protocol.

**Scope.** This changes the validation split only. The **test** split was already TDC's, untouched,
and is still touched once per seed per endpoint at the very end (CLAUDE.md §5).

**Cost of the correction.** All 110 fold artefacts (22 endpoints × 5 seeds) were rebuilt. Molecule-
level features are reused across seeds — they are pure functions of the molecule — so only the
vocabulary and scaler, which are fold-level and must be fitted on the train fold, were refitted per
seed.

## Alternatives rejected

**Keep the local 0.1 scaffold split.** Rejected: it is the deviation CLAUDE.md §2 names, and it
would quietly invalidate every leaderboard comparison the project exists to make.

**Use TDC's split but resample it to a flat 0.125.** Rejected for the same reason, and it is worse
than the first option for being harder to notice — the numbers would look right.

**Use TDC's split for the final run and a local one while iterating.** Rejected: two split regimes
means every intermediate result needs a note saying which one produced it, and the note gets lost.

## Notes

The 0.220 fraction on `solubility_aqsoldb` was first read as a bug in our mapping code — the
hypothesis being that duplicate SMILES were matching into both sides. That was measured and
disproved: TDC's own partition is 6,232/1,753 with **zero** SMILES shared between the sides. The
unevenness is upstream and intended. Recorded because the wrong diagnosis was the plausible one.
