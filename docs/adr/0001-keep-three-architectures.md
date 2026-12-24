# ADR-0001 — Keep three architectures, fuse them in parallel

**Status:** Accepted · **Date:** 2026-12-23

## Context

The original project proposed combining GNN, CNN and RNN. Chapter 3 of the write-up described them
as a chain — "GNN to CNN to RNN" — with each feeding the next. Chapter 4's actual code did something
different: it encoded the three views separately and concatenated the feature vectors.

The author has asked that all three architectures be retained, with the best variant chosen for
each.

## Decision

Keep all three. Run them **in parallel** as independent encoders of the same molecule, and fuse
their output vectors with a learned per-branch gate before a shared trunk.

## Rationale

Chaining is not merely suboptimal; it is undefined. A GNN consumes a node-feature matrix and an edge
index. A CNN emits a feature map and an LSTM emits a hidden-state vector — neither contains atoms or
bonds, so a downstream GNN has nothing to pass messages along. The structure the GNN exists to
exploit has already been destroyed by whatever sits in front of it. The question "what are the nodes
and edges of your GNN input here?" ends that design in one sentence.

Parallel fusion avoids this. Each encoder reads the raw molecule in the representation it was
designed for, and combination happens at the vector level, where combining is meaningful. It is also
what the original code already did, so this decision contradicts the previous write-up's prose but
not its implementation.

The gate adds something the original lacked: a readable weight per branch per endpoint, which turns
"we combined three models" into evidence about which representation each property depends on.

## Consequences

- Three encoders train and can be evaluated independently, which makes the ablation grid natural.
- Each branch must produce a fixed-length vector; the graph branch needs a pooling readout.
- The gate must be exposed for inspection; this is a reporting requirement, not an optimisation.
- The write-up's Chapter 3 narrative needs correcting to match.

## Alternatives rejected

- **Chained pipeline** — undefined, as above.
- **Two branches (GNN + fingerprints)** — probably competitive and simpler, but discards the RNN
  the author wants retained and loses the comparison that makes the project interesting.
- **A single GNN** — the strongest published approach is close to this, but it answers no question
  the leaderboard has not already answered.
