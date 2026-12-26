#!/usr/bin/env python3
"""PRE-REGISTERED criterion for whether the gate reparameterisation worked.

Written 2026-12-26, BEFORE any post-fix gnn_lstm run existed. The point of writing it first is
that every outcome reads as consistent with a prediction once the numbers are visible: a rise
confirms the fix, a flat result "shows the gate was never the bottleneck", a fall "shows the
regularisation was too strong". Fixing the thresholds in advance is what makes the test a test.

    python scripts/analyse_gate_outcome.py            # from ml/
    python scripts/analyse_gate_outcome.py --pre results/ablation_gnn_lstm_pregate.parquet

-------------------------------------------------------------------------------------------
WHAT IS BEING TESTED, AND WHAT THE BASELINE ACTUALLY ESTABLISHES

The baseline result is: grouping each endpoint's five pre-fix seeds by which branch its gate
collapsed onto, the GNN-winning group scored better on 5 of the 5 endpoints where both branches
won at least once (margins 0.036-0.124, sign test p = 0.031).

**That result is CORRELATIONAL, and the earlier write-up overstated it.** It groups seeds by an
OUTCOME -- which branch the gate happened to settle on -- and then compares scores between those
groups. A seed whose gate settled on the GNN may simply be a seed with a favourable GNN
initialisation, which would raise the score by a route that has nothing to do with the gate. The
gate's winner and the score could both be downstream of the initialisation draw, with no causal
arrow between them. Conditioning on an outcome cannot distinguish those.

So the baseline establishes that collapse direction and score are ASSOCIATED, not that collapse
costs accuracy. **Wave 2 is the causal test**, because the intervention removes the collapse
directly rather than selecting on its result: the comparison is pre-fix seeds against post-fix
seeds, with the parameterisation changed and nothing conditioned on.

One honest limitation of that causal test: the intervention is a BUNDLE. Zero-initialised logits,
entropy regularisation, a logit penalty, branch dropout, a learned global gate, a 10x gate
learning rate and no weight decay on the gate all changed together. A confirmation attributes the
effect to the bundle, not to any one component. Separating them needs an ablation of the
reparameterisation itself, which is not what wave 2 runs.

-------------------------------------------------------------------------------------------
THE EXPECTED EFFECT SIZE, MEASURED RATHER THAN GUESSED

From the 30 pre-fix rows, computed 2026-12-26 before fixing these thresholds:

  mean margin between the winning-branch groups    0.0671
  mean fraction of seeds on the WORSE branch       0.560
  => expected mean gain if the collapse is removed 0.0376

The gain is the margin times the fraction of seeds that collapsed the wrong way, because a seed
that already collapsed onto the better branch has nothing to gain. 0.0376 assumes the fix recovers
the better branch's performance in full, which is optimistic, so the confirmation threshold is set
at roughly half of it.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from admet.eval.metrics import direction

# ---- the pre-registered thresholds. Do not change these to fit a result. -------------------
# Half the measured expectation of 0.0376, because that figure assumes the fix recovers the
# better branch in full.
CONFIRM_MIN_GAIN = 0.020
# Below this is "flat": a tenth of the expected effect, inside seed noise on these endpoints.
REFUTE_MAX_GAIN = 0.005
# WHETHER THE COLLAPSE IS GONE, judged per (seed, path) rather than by one averaged number.
# Revised 2026-12-27. This was `mean saturation < 0.20`, and saturation (frac_open + frac_shut) is
# the wrong statistic for a PER-SAMPLE gate, where per-molecule extremity is the point. On the
# caco2_wang probe it summed seed 2's genuine collapse (spread 0.027) with seeds 1 and 4 routing
# sharply (spreads 0.84 and 0.91) into 0.445, a number describing neither. Thresholds mirror
# scripts/check_gate_health.py and are calibrated on those five seeds, as its docstring states.
MIN_SPREAD = 0.15
MAX_FRAC_SHUT = 0.30
MAX_FAILING_CELLS = 1 / 3
# Pre-fix cross-seed gate sd was ~0.55, the signature of a variable taking only its two extremes.
MAX_CROSS_SEED_SD = 0.15
# A global gate this close to an extreme on EVERY path is the over-correction case: raising the
# learning rate 10x and removing weight decay on a previously pinned parameter is a large change
# in both directions, and pinning at the other end would look like a confident finding.
OVER_CORRECTED_EDGE = 0.05
# Fraction of the compared endpoints that must improve, alongside the mean. Not a significance
# test on its own: with six endpoints a sign test needs 6/6 for p < 0.05, so the mean gain is the
# primary measure and this guards against one endpoint carrying the whole result.
MIN_FRACTION_IMPROVED = 4 / 6
# How many of the six overlapping endpoints must be present before this script judges anything.
# Added 2026-12-27. With one endpoint, "100% improved" is one number and `MIN_FRACTION_IMPROVED`
# (written for six) is satisfied trivially -- the probe's single endpoint read CONFIRMS, which is
# not a thing one endpoint can establish. The probe's gate health is judged by
# scripts/check_gate_health.py; the SCORE outcome is judged here, and needs the batch.
MIN_ENDPOINTS_TO_JUDGE = 4


def _signed(metric: str) -> int:
    return -1 if direction(metric) == "minimise" else 1


def endpoint_means(frame: pd.DataFrame) -> dict[str, tuple[str, float, int]]:
    """endpoint -> (metric, mean test score, seed count)."""
    out: dict[str, tuple[str, float, int]] = {}
    for dataset, group in frame.groupby("dataset"):
        out[str(dataset)] = (
            str(group["metric"].iloc[0]),
            float(group["test_score"].mean()),
            len(group),
        )
    return out


def gate_statistics(frame: pd.DataFrame) -> dict[str, Any]:
    """Per-sample routing, cross-seed spread and the global gates, from the post-fix records."""
    saturations: list[float] = []
    globals_seen: dict[str, list[float]] = {}
    per_endpoint_gate: dict[str, dict[str, list[float]]] = {}
    cells: dict[tuple[str, int, str], dict[str, float]] = {}

    for row in frame.itertuples():
        gates = json.loads(getattr(row, "gates", "") or "{}")
        for key, value in gates.items():
            body = key.removeprefix("gate_")
            for statistic in ("p10", "p90", "frac_shut"):
                if key.startswith("gate_") and body.endswith("_" + statistic):
                    cell = (str(row.dataset), int(row.seed), body.removesuffix("_" + statistic))
                    cells.setdefault(cell, {})[statistic] = float(value)
            if key.endswith("_saturation"):
                saturations.append(float(value))
            elif key.startswith("global_gate_"):
                globals_seen.setdefault(key, []).append(float(value))
            elif key.startswith("gate_") and not any(
                key.endswith(s) for s in ("_p10", "_p50", "_p90", "_frac_shut", "_frac_open")
            ):
                per_endpoint_gate.setdefault(str(row.dataset), {}).setdefault(key, []).append(
                    float(value)
                )

    # The spread of a path's gate ACROSS SEEDS of one endpoint. Pre-fix this was ~0.55 because
    # a different branch won each seed; a gate that weights rather than switches should agree.
    spreads = [
        statistics.pstdev(values)
        for paths in per_endpoint_gate.values()
        for values in paths.values()
        if len(values) > 1
    ]

    # A cell fails if its gate gives every molecule the same weight, or shuts a branch off for
    # most of them. Not averaged across seeds: averaging is what hid seed 2.
    failing = [
        f"{dataset} seed {seed} {path}"
        for (dataset, seed, path), stat in sorted(cells.items())
        if (stat.get("p90", 0.0) - stat.get("p10", 0.0)) < MIN_SPREAD
        or stat.get("frac_shut", 0.0) > MAX_FRAC_SHUT
    ]

    return {
        "mean_saturation": statistics.mean(saturations) if saturations else float("nan"),
        "max_saturation": max(saturations) if saturations else float("nan"),
        "failing_cells": failing,
        "total_cells": len(cells),
        "failing_fraction": (len(failing) / len(cells)) if cells else float("nan"),
        "cross_seed_sd": statistics.mean(spreads) if spreads else float("nan"),
        "global_gates": {k: statistics.mean(v) for k, v in sorted(globals_seen.items())},
        "has_post_fix_keys": bool(saturations),
    }


def verdict(pre: pd.DataFrame, post: pd.DataFrame) -> tuple[str, list[str], dict[str, Any]]:
    """The pre-registered decision. Returns (verdict, reasons, measurements)."""
    before = endpoint_means(pre)
    after = endpoint_means(post)
    shared = sorted(set(before) & set(after))

    gains: dict[str, float] = {}
    for name in shared:
        metric, pre_mean, _ = before[name]
        _, post_mean, _ = after[name]
        gains[name] = _signed(metric) * (post_mean - pre_mean)

    stats = gate_statistics(post)
    mean_gain = statistics.mean(gains.values()) if gains else float("nan")
    improved = sum(1 for g in gains.values() if g > 0)
    fraction = improved / len(gains) if gains else 0.0
    routing = stats["failing_fraction"] < MAX_FAILING_CELLS
    stable = stats["cross_seed_sd"] < MAX_CROSS_SEED_SD

    pinned = [
        name
        for name, value in stats["global_gates"].items()
        if value < OVER_CORRECTED_EDGE or value > 1 - OVER_CORRECTED_EDGE
    ]

    measurements = {
        "endpoints_compared": shared,
        "gains": gains,
        "mean_gain": mean_gain,
        "fraction_improved": fraction,
        **stats,
        "pinned_global_gates": pinned,
    }
    reasons: list[str] = []

    if not shared:
        return (
            "NO DATA",
            ["no endpoint appears in both the pre-fix and post-fix records"],
            measurements,
        )

    if len(shared) < MIN_ENDPOINTS_TO_JUDGE:
        return (
            "INSUFFICIENT DATA",
            [
                f"only {len(shared)} of the 6 overlapping endpoints are present "
                f"({', '.join(shared)}); {MIN_ENDPOINTS_TO_JUDGE} are needed before a mean over "
                "endpoints means anything",
                f"the numbers so far: mean gain {mean_gain:+.4f}, {improved}/{len(gains)} improved",
            ],
            measurements,
        )

    if pinned and len(pinned) == len(stats["global_gates"]):
        reasons.append(f"every global gate is pinned at an extreme: {pinned}")
        return "OVER-CORRECTED", reasons, measurements

    if not routing:
        reasons.append(
            f"{len(stats['failing_cells'])} of {stats['total_cells']} (seed, path) cells are not "
            f"routing ({stats['failing_fraction']:.0%} >= {MAX_FAILING_CELLS:.0%}): the collapse "
            "is not gone, so a score change cannot be attributed to removing it"
        )
        reasons.extend(f"  {cell}" for cell in stats["failing_cells"][:6])
        return "AMBIGUOUS", reasons, measurements

    if mean_gain >= CONFIRM_MIN_GAIN and fraction >= MIN_FRACTION_IMPROVED and stable:
        reasons.append(f"mean gain {mean_gain:+.4f} >= {CONFIRM_MIN_GAIN}")
        reasons.append(f"{improved} of {len(gains)} endpoints improved")
        reasons.append(
            f"{stats['total_cells'] - len(stats['failing_cells'])} of {stats['total_cells']} "
            f"cells routing, cross-seed sd {stats['cross_seed_sd']:.3f}"
        )
        return "CONFIRMS", reasons, measurements

    if mean_gain <= REFUTE_MAX_GAIN:
        reasons.append(
            f"mean gain {mean_gain:+.4f} <= {REFUTE_MAX_GAIN} while "
            f"{stats['total_cells'] - len(stats['failing_cells'])} of {stats['total_cells']} "
            "cells are routing"
        )
        reasons.append(
            "the collapse was removed and bought nothing: the association in the pre-fix data was "
            "not a cost the gate was imposing"
        )
        return "REFUTES", reasons, measurements

    if not stable:
        reasons.append(f"cross-seed gate sd {stats['cross_seed_sd']:.3f} >= {MAX_CROSS_SEED_SD}")
    if mean_gain < CONFIRM_MIN_GAIN:
        reasons.append(
            f"mean gain {mean_gain:+.4f} is between {REFUTE_MAX_GAIN} and {CONFIRM_MIN_GAIN}: the "
            "direction is right and the magnitude is below the pre-registered effect"
        )
    if fraction < MIN_FRACTION_IMPROVED:
        reasons.append(f"only {improved} of {len(gains)} endpoints improved")
    return "AMBIGUOUS", reasons, measurements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pre-registered gate-outcome criterion.")
    parser.add_argument(
        "--pre", type=Path, default=Path("results/ablation_gnn_lstm_pregate.parquet")
    )
    parser.add_argument(
        "--post", type=Path, default=Path("results/ablation_gnn_lstm_scratch.parquet")
    )
    parser.add_argument("--out", type=Path, default=Path("results/gate_outcome.csv"))
    args = parser.parse_args(argv)

    if not args.pre.is_file():
        print(f"no pre-fix baseline at {args.pre}", file=sys.stderr)
        return 2
    if not args.post.is_file():
        print(f"post-fix record not written yet ({args.post}); nothing to judge.")
        print("The criterion above is fixed and will be applied unchanged when it lands.")
        return 0

    pre = pd.read_parquet(args.pre)
    post = pd.read_parquet(args.post)
    outcome, reasons, measurements = verdict(pre, post)

    print(f"pre  : {len(pre):3d} rows, {pre['dataset'].nunique()} endpoints")
    print(f"post : {len(post):3d} rows, {post['dataset'].nunique()} endpoints")
    print()
    print(f"{'endpoint':28s} {'gain':>9s}")
    for name, gain in sorted(measurements["gains"].items()):
        print(f"{name:28s} {gain:+9.4f}")
    print()
    print(f"mean gain      : {measurements['mean_gain']:+.4f}  (confirm >= {CONFIRM_MIN_GAIN})")
    print(f"improved       : {measurements['fraction_improved']:.0%}")
    print(
        f"routing        : {measurements['total_cells'] - len(measurements['failing_cells'])}"
        f"/{measurements['total_cells']} cells  "
        f"(halt at >= {MAX_FAILING_CELLS:.0%} failing)"
    )
    print(f"mean saturation: {measurements['mean_saturation']:.4f}  (reported, not a criterion)")
    print(f"cross-seed sd  : {measurements['cross_seed_sd']:.4f}  (must be < {MAX_CROSS_SEED_SD})")
    print(f"global gates   : {measurements['global_gates']}")
    print()
    print(f"VERDICT: {outcome}")
    for reason in reasons:
        print(f"  - {reason}")
    print()
    print("This is the causal test. The pre-fix 5/5, p=0.031 result is correlational: it groups")
    print("seeds by which branch won, which conditions on an outcome.")

    pd.DataFrame(
        [
            {
                "endpoint": name,
                "gain": gain,
                "verdict": outcome,
                "mean_gain": measurements["mean_gain"],
                "mean_saturation": measurements["mean_saturation"],
                "cross_seed_sd": measurements["cross_seed_sd"],
            }
            for name, gain in sorted(measurements["gains"].items())
        ]
    ).to_csv(args.out, index=False)
    print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
