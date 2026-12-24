# ADR-0005 — Feasibility is retrosynthesis, not SAscore regression

**Status:** Accepted · **Date:** 2026-12-23

## Context

The project title promises feasibility alongside ADMET. The original Chapter 3 defined it as
**synthetic feasibility** — can this molecule actually be made — and assigned it to the RNN via
retrosynthesis on USPTO and Reaxys data. The Chapter 4 code never implemented it; the LSTM was used
only as a third ADMET branch. Half the title was promised and never built.

The author asked whether the RNN can be used for feasibility.

## Decision

Yes, and it is the right job for it. Build a sequence-to-sequence LSTM with attention for one-step
retrosynthesis on USPTO-50k: canonical product SMILES in, reactant SMILES out, beam search decoding,
evaluated by top-k exact match. A molecule whose predicted reactants are purchasable building blocks
is flagged feasible.

QED, Lipinski and SAscore are computed with RDKit and reported, never predicted.

## Rationale

Retrosynthesis is the one genuinely sequential task in this project. Reaction SMILES have grammar
and ordering that a sequence model is built for, and neither the GNN nor the CNN can substitute.
That gives the RNN a defensible role beyond being a weaker third opinion on ADMET.

The tempting shortcut — train the LSTM to predict SAscore — must be refused. SAscore is a
deterministic formula over fragment frequencies and molecular complexity. Predicting it from the
molecule is learning a calculator, which is precisely the failure that invalidated the original
implementation. The same logic that rules out MolWt as a label rules out SAscore.

## Consequences

- A second dataset (USPTO-50k) and a second tokenisation path, though the tokeniser is shared.
- An independent workstream that can run alongside phases 2–5 and be handed to a second week or a
  second person.
- Expectations must be set honestly: published top-1 accuracy on USPTO-50k for sequence models sits
  well below graph-based methods, and a from-scratch LSTM will land lower. It is reported as a
  flag with its measured accuracy, not as a synthesis planner.
- The invalid-SMILES rate of the decoder must be reported; it is the number that reveals whether
  the model learned chemistry or learned to emit plausible strings.
- If the track is not built, the title and abstract must be narrowed to ADMET alone.

## Alternatives rejected

- **Regress SAscore** — learning a calculator. Rejected on principle.
- **Classify feasible/infeasible from a curated list** — no such labelled dataset exists at useful
  scale.
- **Multi-step retrosynthesis planning** — a research project in itself; out of scope.
- **A graph-based retrosynthesis model** — stronger, but removes the RNN's reason to exist here.
