#!/usr/bin/env python3
"""Decide, from one endpoint, whether a gated sweep should spend the other eighty-eight runs.

TWO GATES, TWO CRITERIA. Until 2026-12-27 this script judged both by one number, `saturation`
(= frac_open + frac_shut, the fraction of molecules at either extreme), and halted the wave when
it exceeded 0.2. That is the right statistic for the GLOBAL gate, which is one value per path per
endpoint: a single value at an extreme is a collapse. It is the wrong statistic for the PER-SAMPLE
gate, where per-molecule extremity is the entire point -- a gate that routes one molecule to the
graph and the next to the sequence SHOULD read as saturated.

It cost a wave. The `caco2_wang` probe summed a genuine collapse in seed 2 (p10 0.953, p50 0.969,
p90 0.980 -- every molecule the same) with healthy sharp routing in seeds 1 and 4 (p90-p10 of 0.84
and 0.91) and returned 0.445, which meant nothing. The run was halted while scores had improved on
5 of 5 seeds.

So:

  PER-SAMPLE gate, judged per (seed, path) on
      p90 - p10 spread  -- does the gate distinguish molecules at all?
      frac_shut         -- is a branch switched off for most of them?

  GLOBAL gate, judged per path on
      |mean - 0.5|      -- has the endpoint-level weighting trained off its initialisation?
      cross-seed sd     -- is that weighting a property of the endpoint or of the seed?

Saturation is still PRINTED, because it is a real description of the distribution, and is no
longer a criterion for the per-sample gate.

HOW THESE THRESHOLDS WERE SET, stated plainly because it bears on what a pass means. They were
chosen from the five pre-warmup `caco2_wang` seeds -- data already seen -- to separate seed 2's
collapse from the four healthy seeds with margin on both sides. They are therefore CALIBRATED,
not blind. What makes the next run a test is that the runs themselves are new: the gate now warms
up for five epochs and the entropy term is load-balancing rather than per-molecule. The
thresholds are fixed here, in the repository, before those runs exist.

    python scripts/check_gate_health.py --results results/ablation_gnn_lstm_scratch.parquet \
        --endpoint caco2_wang

Exit 0 pass, 1 fail (the sweep should stop), 2 the record is unreadable or predates the gate.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

# ── PER-SAMPLE criterion ───────────────────────────────────────────────────────────────────────
#: Minimum p90 - p10 of the per-sample gate. Below this the gate gives every molecule the same
#: weight and is not routing. Measured: seed 2's collapsed path 0.027; the four healthy seeds
#: 0.365 to 0.913. The line sits ~5x above the collapse and ~2.4x below the healthy minimum.
MIN_SPREAD = 0.15
#: Maximum fraction of molecules for which a branch is fully shut. Measured: 0.000 on every gnn
#: path and 0.000 to 0.124 on four lstm paths, against 0.511 on seed 2's.
MAX_FRAC_SHUT = 0.30
#: Fraction of (seed, path) cells allowed to fail the two above. One bad seed in five is reported
#: loudly and does not halt an 88-run wave; a third or more of cells failing is systematic.
MAX_FAILING_CELLS = 1 / 3

# ── GLOBAL criterion ───────────────────────────────────────────────────────────────────────────
#: At least one path's endpoint-level gate must sit this far from 0.5, or the gate has not trained
#: and the heatmap reads "every branch matters equally everywhere" when nothing happened.
#: Measured: gnn 0.0814 from 0.5, lstm 0.0056. Requiring it of EVERY path would be wrong -- an
#: endpoint that genuinely weights two branches alike should be allowed to say so.
MIN_GLOBAL_DISTANCE = 0.05
#: Maximum standard deviation of a path's global gate across seeds. Above this the endpoint-level
#: weighting is a property of the initialisation, not of the endpoint. Measured: 0.029 (gnn) and
#: 0.016 (lstm) post-fix, against ~0.55 under the pre-fix collapse.
MAX_GLOBAL_CROSS_SEED_SD = 0.10
#: How close to 0 or 1 counts as pinned. `MIN_GLOBAL_DISTANCE` is one-sided -- it catches a gate
#: that never left its initialisation and passes one driven to the far extreme, which is the
#: over-correction case a 10x learning rate with no weight decay can produce. A gate pinned at
#: 0.02 reads as a confident finding ("this endpoint needs only the graph") rather than a bug.
#: One pinned path can be legitimate; EVERY path pinned is the runaway.
OVER_CORRECTED_EDGE = 0.05


def read_gate_cells(frame: pd.DataFrame) -> tuple[dict, dict, list[float]]:
    """Per-(seed, path) per-sample statistics, per-path global values, and the saturations."""
    per_sample: dict[tuple[int, str], dict[str, float]] = defaultdict(dict)
    global_by_path: dict[str, list[float]] = defaultdict(list)
    saturations: list[float] = []

    for row in frame.itertuples():
        seed = int(getattr(row, "seed", -1))
        gates = json.loads(getattr(row, "gates", "") or "{}")
        for key, value in gates.items():
            value = float(value)
            if key.startswith("global_gate_"):
                global_by_path[key.removeprefix("global_gate_")].append(value)
                continue
            if not key.startswith("gate_"):
                continue
            body = key.removeprefix("gate_")
            for statistic in ("p10", "p90", "frac_shut", "frac_open", "saturation"):
                if body.endswith("_" + statistic):
                    per_sample[(seed, body.removesuffix("_" + statistic))][statistic] = value
                    if statistic == "saturation":
                        saturations.append(value)
                    break
    return dict(per_sample), dict(global_by_path), saturations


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

    per_sample, global_by_path, saturations = read_gate_cells(frame)
    if not per_sample or not global_by_path:
        print(
            f"{args.results} carries no post-fix gate keys; it predates the reparameterisation",
            file=sys.stderr,
        )
        return 2

    print(f"rows            : {len(frame)} across {frame['dataset'].nunique()} endpoint(s)")
    print()
    print("PER-SAMPLE gate, per (seed, path):")
    failing: list[str] = []
    for (seed, path), stats in sorted(per_sample.items()):
        spread = stats.get("p90", float("nan")) - stats.get("p10", float("nan"))
        shut = stats.get("frac_shut", float("nan"))
        reasons = []
        if spread < MIN_SPREAD:
            reasons.append(f"spread {spread:.3f} < {MIN_SPREAD}")
        if shut > MAX_FRAC_SHUT:
            reasons.append(f"frac_shut {shut:.3f} > {MAX_FRAC_SHUT}")
        mark = "FAIL" if reasons else "ok  "
        if reasons:
            failing.append(f"seed {seed} {path}: {'; '.join(reasons)}")
        print(
            f"  {mark} seed {seed} {path:12s} spread {spread:.3f}  frac_shut {shut:.3f}"
            f"  saturation {stats.get('saturation', float('nan')):.3f}"
        )
    cells = len(per_sample)
    failing_fraction = len(failing) / cells if cells else 0.0
    print(
        f"  -> {len(failing)}/{cells} cells failing ({failing_fraction:.0%}), "
        f"halt at >= {MAX_FAILING_CELLS:.0%}"
    )
    if saturations:
        print(
            f"  -> mean saturation {statistics.mean(saturations):.4f} "
            "(reported, NOT a criterion for this gate -- see the module docstring)"
        )

    print()
    print("GLOBAL gate, per path:")
    distances: list[float] = []
    unstable: list[str] = []
    for path, values in sorted(global_by_path.items()):
        mean = statistics.mean(values)
        sd = statistics.stdev(values) if len(values) > 1 else 0.0
        distance = abs(mean - 0.5)
        distances.append(distance)
        if sd > MAX_GLOBAL_CROSS_SEED_SD:
            unstable.append(f"{path}: cross-seed sd {sd:.3f} > {MAX_GLOBAL_CROSS_SEED_SD}")
        print(
            f"  {path:12s} mean {mean:.4f}  |mean-0.5| {distance:.4f}  cross-seed sd {sd:.4f}"
            f"  n={len(values)}"
        )
    moved = max(distances) if distances else 0.0
    pinned = [
        path
        for path, values in sorted(global_by_path.items())
        if not OVER_CORRECTED_EDGE <= statistics.mean(values) <= 1 - OVER_CORRECTED_EDGE
    ]
    print(f"  -> furthest path sits {moved:.4f} from 0.5, need >= {MIN_GLOBAL_DISTANCE}")
    print(f"  -> pinned at an extreme: {pinned or 'none'}  (edge {OVER_CORRECTED_EDGE})")

    problems: list[str] = []
    if pinned and len(pinned) == len(global_by_path):
        problems.append(
            f"every global gate is pinned at an extreme ({pinned}). A 10x learning rate with no "
            "weight decay has driven the endpoint-level gate into the opposite saturation."
        )
    if failing_fraction >= MAX_FAILING_CELLS:
        problems.append(
            f"{len(failing)} of {cells} (seed, path) cells show a per-sample gate that is not "
            f"routing: {'; '.join(failing[:6])}"
        )
    if moved < MIN_GLOBAL_DISTANCE:
        problems.append(
            f"no global gate moved more than {moved:.4f} from 0.5: the endpoint-level gate has "
            "not trained, and the heatmap would report equality that was never measured."
        )
    problems.extend(unstable)

    if problems:
        print("\nFAIL -- the sweep should not continue:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print(
            "\nLook at gate_warmup_epochs (longer hold), gate_lr_scale, and whether the entropy "
            "term is the batch-mean form. Rerun the probe before spending the rest of the wave.",
            file=sys.stderr,
        )
        return 1

    if len(pinned) == 1:
        print(f"\nNOTE: the {pinned[0]} global gate sits at an extreme. One path can legitimately")
        print("do that if the endpoint does not need that branch. Worth a look, not a fault.")
    if failing:
        print(
            f"\nNOTE: {len(failing)}/{cells} cell(s) below the per-sample bar, under the "
            f"{MAX_FAILING_CELLS:.0%} halt line:"
        )
        for reason in failing:
            print(f"  - {reason}")
        print(
            "Reported rather than halted: one bad seed in five is a seed, not a parameterisation."
        )
    print("\nPASS -- the per-sample gate routes and the global gate has trained. Continue.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
