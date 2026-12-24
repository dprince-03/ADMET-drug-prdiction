# ADR-0002 — PyTorch and PyTorch Geometric

**Status:** Accepted · **Date:** 2026-12-23

## Context

The original implementation used TensorFlow and Keras, with Spektral for graphs. The author has
decided not to reuse any of that code.

## Decision

PyTorch 2.x with PyTorch Geometric. PyTorch Lightning for the training loop. TensorFlow is not a
dependency.

## Rationale

The one real argument for staying in TensorFlow was reuse of existing code, and that argument is
gone.

Against it: PyTorch Geometric handles batching of variable-size molecular graphs properly, which is
the central mechanical difficulty of this project — thirty-two molecules with different atom counts
become one disjoint graph with a batch vector, and every layer and pooling operation respects it.
Doing the same in Keras is a persistent nuisance. PyG also ships GINE, AttentiveFP and the other
layers this project will try, so switching architectures is a config change.

Beyond that, essentially every published ADMET baseline worth comparing against is written in
PyTorch, including Chemprop, which the current leaderboard leader uses. Reading and reproducing
their work is materially easier from inside the same ecosystem.

## Consequences

- No Keras code survives; the rebuild is from scratch, which was already decided.
- A learning cost if PyTorch Geometric is new; phase 1 is budgeted accordingly.
- Lightning constrains the training loop's shape, which is a benefit here — checkpointing, seeding
  and logging stop being hand-rolled.

## Alternatives rejected

- **TensorFlow + Spektral** — only reuse justified it.
- **DGL instead of PyG** — comparable, smaller ecosystem for molecular work specifically.
- **Chemprop as a library rather than building the GNN** — tempting, and worth using as a reference
  implementation, but the project's purpose includes building the encoder.
