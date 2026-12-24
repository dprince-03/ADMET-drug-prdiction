# ADR-0007 — Single-task models before the 22-head joint model

**Status:** Accepted · **Date:** 2026-12-23

## Context

The architecture supports 22 prediction heads on a shared trunk with a masked loss, and the original
write-up proposed multi-task learning across ADMET and feasibility simultaneously. Multi-task
training is attractive here because most endpoints are small and shared representations could help
them.

## Decision

Train one model per endpoint first. The 22-head joint model is a phase-5 experiment, justified only
if it demonstrably improves the small endpoints.

## Rationale

The 22 datasets come from different assays with almost no compound overlap, so in a joint model
nearly every row has a label for exactly one head. The masked loss handles this correctly, but it
means the "shared representation" is being learned from a set of disjoint tasks — the benefit is
real but not guaranteed, and the failure modes (one large endpoint dominating the gradient, task
interference on the small ones) are easy to hit and hard to diagnose.

Single-task models are simpler to debug, give clean per-endpoint numbers, and are what the ablation
grid needs: five configurations × 22 endpoints requires per-endpoint training regardless. Building
them first costs nothing that the grid did not already require.

Starting joint would mean debugging masking, loss weighting, task interference and the three-branch
fusion at the same time.

## Consequences

- 550 runs for the grid, each small. This is cheap — most endpoints train in minutes.
- Per-endpoint hyperparameters are possible, which suits datasets ranging from 475 to 13,130 rows.
- The multi-task code path (masked loss, 22 heads) is still implemented and tested from the start,
  so the phase-5 experiment is a config change rather than a rewrite.
- If joint training does help the small endpoints, that is itself a reportable finding, measured
  against the single-task numbers already in hand.

## Alternatives rejected

- **Joint multi-task from the start** — more moving parts, no baseline to measure the benefit
  against.
- **Never doing multi-task** — discards a plausible source of improvement on exactly the endpoints
  that need it most.
