# ADR-0012 — Standardisation collapses 30 molecules across the TDC split boundary; the training-side copy is removed

**Status:** Accepted · **Date:** 2026-12-25 · **Amends** [04-DATA](../04-DATA.md) §6, [12-RISKS](../12-RISKS.md) R-2

## Context

[04-DATA](../04-DATA.md) §6 step 8 says the pipeline must assert that no InChIKey appears in both
partitions, and fail if one does. During the first full run of `admet data prepare` that assertion
fired on `ames`, and an audit of all 22 endpoints found **30 affected molecules across 7 of them**:

| Endpoint | Molecules | Endpoint | Molecules |
|---|---|---|---|
| `solubility_aqsoldb` | 8 | `cyp2d6_veith` | 4 |
| `herg` | 7 | `cyp3a4_veith` | 4 |
| `cyp2c9_veith` | 4 | `bbb_martins` | 2 |
| `ames` | 1 | *(the other 15)* | 0 |

The important fact is that **TDC's split is not at fault**. At raw-SMILES level the overlap across
all 22 endpoints is exactly zero — verified before any cleaning ran. The collapse is created by our
own standardisation, through two mechanisms:

**Tautomers and protonation states.** `ames`, `cyp2c9_veith` and `herg`. TDC supplies two rows that
differ only in where the hydrogens sit:

```
N#Cc1cc2nc([O-])c([O-])nc2cc1[N+](=O)[O-]     (train_val)
N#Cc1cc2[nH]c(=O)c(=O)[nH]c2cc1[N+](=O)[O-]   (test)
```

Those are the enolate and keto forms of one compound. Neutralisation maps both to the same
structure, and the InChIKey agrees.

**Parent compound versus salt or co-crystal.** `bbb_martins`, the two remaining CYP sets and
`solubility_aqsoldb`. One row is the bare compound, the other the same compound with a counter-ion
or co-former attached:

```
O=C1C=CC(=O)C=C1                      (one split)
O=C1C=CC(=O)C=C1.Oc1ccc(O)cc1         (the other)
```

Salt-stripping keeps the largest organic fragment, so both reduce to the same parent.

Neither standardisation step is optional. Without salt-stripping a measured property gets attributed
to a sodium ion; without neutralisation the same drug appears as several unrelated structures. The
collapse is a *consequence of doing the cleaning correctly*, which is why it cannot simply be
configured away.

This creates a genuine conflict between two rules that normally agree:

- [CLAUDE.md](../../CLAUDE.md) §2 — the TDC split is used exactly as supplied. Removing any row is a
  deviation from the published protocol.
- [12-RISKS](../12-RISKS.md) R-2 — a molecule present in both train and test invalidates every
  metric for that endpoint.

Thirty molecules is small — between 0.08% and 0.09% of the affected endpoints — but "small leak" is
not a category this project recognises.

## Decision

**Remove the training-side copy. Never the test-side copy.** The policy lives in
`configs/clean/default.yaml` as `cross_split_duplicates`, with three values:

| Value | Behaviour |
|---|---|
| `drop_from_train` | Remove the `train_val` row, leave `test` untouched. **Default.** |
| `fail` | Raise and stop, treating the collapse as a data error. |
| `keep` | Keep both, accepting the leak. Exists only to measure how much it inflates a score. |

Every removed row is written to the drop log with the reason
`cross_split_duplicate_removed_from_train`, so the count appears in the per-dataset drop summary
like any other exclusion and the gate's row arithmetic still closes.

## Rationale

**The test set is what comparability rests on.** A metric is comparable with the leaderboard because
it was computed over the same test molecules. Altering `train_val` changes how well we do; altering
`test` changes what the number *means*. Only the second destroys comparability, so only the first is
available to us.

**The error direction is the safe one.** Removing a training molecule can only make our score worse,
never better. If the removal mattered at all, it costs us a fraction of a percent of training data
on seven endpoints. The opposite choice — keeping the leak — would flatter every one of those
numbers by an amount nobody could later quantify.

**`fail` is wrong as a default** because the condition is not an error. The data is exactly as TDC
published it and the cleaning is exactly as specified; stopping the pipeline would mean no endpoint
could be prepared until someone weakened the cleaning, which is the worse outcome.

## Consequences

- Seven endpoints train on marginally less data than their TDC row count implies. The amount is
  recorded per endpoint in the drop log.
- `assert_no_leakage` still runs *after* the policy is applied, so the guarantee it provides is
  unchanged: nothing reaches a model with a molecule in both partitions.
- The write-up must state that 30 molecules were removed under this policy, in the same place it
  reports the other drops. Comparability is claimed for the test set, which is untouched — not for
  the training set, which is not what the leaderboard measures.
- Should TDC ever publish standardised splits, this ADR should be revisited: the collapse would then
  be upstream's to resolve, not ours.
- `keep` exists so the inflation can be measured rather than argued about. If anyone doubts 30
  molecules matter, the experiment is one config override.
