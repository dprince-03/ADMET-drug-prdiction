#!/usr/bin/env python3
"""Halt a gated sweep if the first post-fix endpoint shows the gate has over-corrected.

Raising the gate's learning rate 10x and removing its weight decay is a large change applied to a
parameter that was previously pinned. It is as capable of driving the gate into the OPPOSITE
saturation as of freeing it, and a gate pinned at 1.0 instead of 0.0 produces a heatmap that looks
like a confident finding -- "this endpoint depends entirely on the graph" -- rather than a bug.

So the sweep runs one endpoint, this check runs, and the remaining runs proceed only if it passes.
Finding it out after one endpoint costs one endpoint; after the full wave it costs eighty-eight.

    python scripts/check_gate_health.py --results results/ablation_gnn_lstm_scratch.parquet

Exit 0 healthy, 1 unhealthy (the sweep should stop), 2 the record is unreadable or carries no
post-fix gate keys. Thresholds match scripts/analyse_gate_outcome.py, which is pre-registered.

What this CANNOT tell from one endpoint: whether an extreme gate is wrong. An endpoint may
genuinely not need a branch, and the honest reading of a single pinned gate is "inspect this",
not "the fix failed". What makes it a fault rather than a finding is uniformity -- EVERY path
pinned, on every seed, which is what a runaway learning rate produces and what a real dependence
does not.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

import pandas as pd

# Mirrors analyse_gate_outcome.py. Kept as literals rather than imported, so that editing the
# pre-registered file to loosen a threshold cannot quietly loosen this one too.
OVER_CORRECTED_EDGE = 0.05
MAX_SATURATION = 0.20
# A single pinned path is worth a look; every path pinned is the runaway case.
PINNED_FRACTION_THAT_IS_A_FAULT = 1.0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--endpoint", type=str, default=None, help="Check only this endpoint.")
    args = parser.parse_args(argv)

    if not args.results.is_file():
        print(f"no record at {args.results}", file=sys.stderr)
        return 2

    frame = pd.read_parquet(args.results)
    if args.endpoint:
        frame = frame[frame["dataset"] == args.endpoint]
    if frame.empty:
        print(f"no rows in {args.results} for {args.endpoint or 'any endpoint'}", file=sys.stderr)
        return 2

    globals_by_path: dict[str, list[float]] = {}
    saturations: list[float] = []
    shut: list[float] = []
    for row in frame.itertuples():
        for key, value in (json.loads(getattr(row, "gates", "") or "{}")).items():
            if key.startswith("global_gate_"):
                globals_by_path.setdefault(key, []).append(float(value))
            elif key.endswith("_saturation"):
                saturations.append(float(value))
            elif key.endswith("_frac_shut"):
                shut.append(float(value))

    if not saturations:
        print(
            f"{args.results} carries no post-fix gate keys; it predates the reparameterisation",
            file=sys.stderr,
        )
        return 2

    mean_saturation = statistics.mean(saturations)
    mean_shut = statistics.mean(shut) if shut else float("nan")
    means = {k: statistics.mean(v) for k, v in sorted(globals_by_path.items())}
    pinned = [k for k, v in means.items() if v < OVER_CORRECTED_EDGE or v > 1 - OVER_CORRECTED_EDGE]

    print(f"rows            : {len(frame)} across {frame['dataset'].nunique()} endpoint(s)")
    print(f"global gates    : { ({k: round(v, 4) for k, v in means.items()}) }")
    print(f"mean saturation : {mean_saturation:.4f}  (fault at >= {MAX_SATURATION})")
    print(f"mean frac shut  : {mean_shut:.4f}")
    print(f"pinned paths    : {pinned or 'none'}  (edge {OVER_CORRECTED_EDGE})")

    problems: list[str] = []
    if means and len(pinned) >= PINNED_FRACTION_THAT_IS_A_FAULT * len(means):
        problems.append(
            f"every global gate is pinned at an extreme ({pinned}). A 10x learning rate with no "
            "weight decay has driven the gate into the opposite saturation."
        )
    if mean_saturation >= MAX_SATURATION:
        problems.append(
            f"per-sample saturation {mean_saturation:.3f} >= {MAX_SATURATION}: the collapse the "
            "reparameterisation was meant to remove is still present."
        )

    if problems:
        print("\nUNHEALTHY -- the sweep should not continue:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print(
            "\nLower gate_lr_scale, or raise gate_entropy_weight / gate_logit_penalty, and rerun "
            "the probe before spending the rest of the wave.",
            file=sys.stderr,
        )
        return 1

    if len(pinned) == 1:
        print(f"\nNOTE: {pinned[0]} sits at an extreme. One path can legitimately do that if the")
        print("endpoint does not need that branch. Worth a look, not a fault.")
    print("\nHEALTHY -- the gate is weighting rather than switching. Continue.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
