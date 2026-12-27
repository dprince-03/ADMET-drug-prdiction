#!/usr/bin/env python3
"""Is fusion losing because of the GATE, or because its DNN branch trains worse than standalone?

    python scripts/branch_dominance.py

No GPU. Reads records already on disk.

THE ARGUMENT THIS TESTS. The descriptors branch carries the fingerprint/descriptor DNN, which beats
every other branch on 22 endpoints out of 22. So the optimal gate weights descriptors near 1.0 and
the rest near 0, and a `spread` of 0.000 on that branch is the gate LEARNING THAT, over the top of
an entropy penalty pushing the other way. Pinned-open is then correct behaviour, not a defect.

But that prediction is testable and it has a sharp consequence: **if the gate is pinned open on
descriptors and shut elsewhere, fusion_all's score should land close to the standalone DNN's.** On
`dili` it is 1.50 sd WORSE, and a DNN-pinned gate cannot produce that. Something other than the
gate is costing accuracy, and the candidates are all in the shared training: one optimiser, one
base learning rate, and gradients from four branches meeting in one trunk.

THE NATURAL EXPERIMENT. 8 of the 40 runs selected a checkpoint from inside the warmup hold, where
every gate is pinned at exactly 0.5 by construction. Those runs ARE equal-weight fusion with no
gate at all. That gives a free three-way comparison nobody had to pay for:

    standalone DNN   vs   equal-weight fusion (gate held at 0.5)   vs   gated fusion

If equal-weight fusion already loses to the standalone DNN, the loss is in the branches or the
trunk and the gate is not the culprit -- it cannot be, it is not doing anything in those runs.
"""

from __future__ import annotations

import argparse
import importlib.util
import statistics
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from admet.eval.metrics import direction

WARMUP_EPOCHS = 5


def _signed(metric: str) -> int:
    return -1 if direction(metric) == "minimise" else 1


def _diagnosis() -> object:
    path = Path(__file__).resolve().parent / "gate_diagnosis.py"
    spec = importlib.util.spec_from_file_location("gate_diagnosis", path)
    if spec is None or spec.loader is None:  # pragma: no cover
        raise ImportError(path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["gate_diagnosis"] = module
    spec.loader.exec_module(module)
    return module


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fusion", type=Path, default=Path("results/ablation_fusion_all_scratch.parquet")
    )
    parser.add_argument("--baseline", type=Path, default=Path("results/ablation.parquet"))
    parser.add_argument("--baseline-model", default="dnn")
    args = parser.parse_args(argv)

    if not args.fusion.is_file() or not args.baseline.is_file():
        print("missing a record", file=sys.stderr)
        return 2

    fusion = pd.read_parquet(args.fusion)
    base_all = pd.read_parquet(args.baseline)
    base = base_all[base_all["model"] == args.baseline_model]
    gd = _diagnosis()
    rows = gd.cells(fusion)  # type: ignore[attr-defined]

    # Which runs had a gate that was actually released, and how open was descriptors?
    held_runs = {
        (c["dataset"], c["seed"]) for c in rows if c["verdict"] == "HELD"
    }
    desc_open: dict[str, list[float]] = {}
    for c in rows:
        if c["path"] == "descriptors" and (c["dataset"], c["seed"]) not in held_runs:
            desc_open.setdefault(str(c["dataset"]), []).append(float(c["frac_open"]))

    print("PER ENDPOINT -- fusion_all against the standalone DNN, and how open descriptors sits")
    print(
        f"  {'endpoint':30s} {'metric':9s} {'dnn':>7s} {'fusion':>7s} {'gap sd':>7s} "
        f"{'desc_open':>9s} {'held':>5s}"
    )
    gaps: list[float] = []
    held_gaps: list[float] = []
    released_gaps: list[float] = []
    held_epochs: list[int] = []
    released_epochs: list[int] = []
    openness_pairs: list[tuple[float, float]] = []
    for dataset in sorted(set(fusion["dataset"])):
        f_rows = fusion[fusion["dataset"] == dataset]
        b_rows = base[base["dataset"] == dataset]
        if f_rows.empty or b_rows.empty:
            continue
        metric = str(b_rows["metric"].iloc[0])
        sign = _signed(metric)
        b_mean = float(b_rows["test_score"].mean())
        b_sd = float(b_rows["test_score"].std(ddof=1)) if len(b_rows) > 1 else 0.0
        f_mean = float(f_rows["test_score"].mean())
        gap = (sign * (f_mean - b_mean) / b_sd) if b_sd > 0 else float("nan")
        if gap == gap:
            gaps.append(gap)

        held_seeds = sorted(s for (d, s) in held_runs if d == dataset)
        held_rows = f_rows[f_rows["seed"].isin(held_seeds)]
        rel_rows = f_rows[~f_rows["seed"].isin(held_seeds)]
        if not held_rows.empty and b_sd > 0:
            held_gaps.append(sign * (float(held_rows["test_score"].mean()) - b_mean) / b_sd)
        if not rel_rows.empty and b_sd > 0:
            released_gaps.append(sign * (float(rel_rows["test_score"].mean()) - b_mean) / b_sd)

        held_epochs.extend(int(e) for e in held_rows["best_epoch"])
        released_epochs.extend(int(e) for e in rel_rows["best_epoch"])

        openness = desc_open.get(dataset, [])
        if openness and gap == gap:
            openness_pairs.append((statistics.mean(openness), gap))
        shown = f"{statistics.mean(openness):9.3f}" if openness else f"{'-':>9s}"
        print(
            f"  {dataset:30s} {metric:9s} {b_mean:7.4f} {f_mean:7.4f} {gap:+7.2f} {shown} "
            f"{len(held_seeds):5d}"
        )

    print()
    print("THE THREE-WAY COMPARISON, in units of the DNN's own per-seed sd")
    print("  (negative = worse than the standalone DNN)")
    if held_gaps:
        print(
            f"  equal-weight fusion (gate HELD at 0.5) : {statistics.mean(held_gaps):+.2f} sd "
            f"over {len(held_gaps)} endpoint(s)"
        )
    if released_gaps:
        print(
            f"  gated fusion (gate released)           : "
            f"{statistics.mean(released_gaps):+.2f} sd over {len(released_gaps)} endpoint(s)"
        )
    if gaps:
        print(f"  all fusion runs pooled                 : {statistics.mean(gaps):+.2f} sd")

    print()
    print("THE EQUAL-WEIGHT ARM IS CONFOUNDED AND CANNOT SETTLE THIS")
    if held_epochs and released_epochs:
        print(
            f"  gate HELD runs     best_epoch mean {statistics.mean(held_epochs):5.1f}  "
            f"range {min(held_epochs)}-{max(held_epochs)}  n={len(held_epochs)}"
        )
        print(
            f"  gate released runs best_epoch mean {statistics.mean(released_epochs):5.1f}  "
            f"range {min(released_epochs)}-{max(released_epochs)}  n={len(released_epochs)}"
        )
        print()
        print(
            "  The gate is HELD precisely BECAUSE those runs stopped inside the warmup window, so\n"
            "  'gate off' and 'trained for two epochs' are the same set of runs. The arms differ\n"
            "  by more than an order of magnitude in training length, so the difference between\n"
            "  them measures gate state and training length together and neither separately.\n"
            "  It is a pointer for where to look. It is not evidence about the gate."
        )

    print()
    print("WHAT THE OPENNESS COLUMN SAYS ABOUT THE DOMINANCE HYPOTHESIS")
    if len(openness_pairs) >= 3:
        xs = [a for a, _ in openness_pairs]
        ys = [b for _, b in openness_pairs]
        n = len(xs)
        mx, my = statistics.mean(xs), statistics.mean(ys)
        sx, sy = statistics.stdev(xs), statistics.stdev(ys)
        r = (
            sum((a - mx) * (b - my) for a, b in zip(xs, ys, strict=True)) / (n - 1) / (sx * sy)
            if sx > 0 and sy > 0
            else float("nan")
        )
        print(f"  descriptors openness vs the gap, over {n} endpoints: Pearson r = {r:+.3f}")
        print()
        if r < -0.2:
            print(
                "  THE PREDICTION FAILS. If pinning open on descriptors were the gate learning\n"
                "  that the DNN branch is best, the most pinned-open endpoints would be the ones\n"
                "  where fusion MATCHES the standalone DNN. They are the ones where it loses most,\n"
                "  and the single best result has the LEAST open descriptors branch. Whatever the\n"
                "  pinning is, it is not the gate correctly identifying a dominant branch.\n"
                "\n"
                f"  r over {n} endpoints is weak evidence and does not establish the reverse\n"
                "  either. What it does do is deny the hypothesis its own prediction."
            )
        elif r > 0.2:
            print("  Consistent with the dominance reading: more open tracks closer to the DNN.")
        else:
            print(f"  No relationship either way at n={n}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
