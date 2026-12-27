#!/usr/bin/env python3
"""Classify what each (endpoint, seed, branch) gate is actually DOING, from records on disk.

    python scripts/gate_diagnosis.py --results results/ablation_fusion_all_scratch.parquet
    python scripts/gate_diagnosis.py --results <...> --endpoint dili

No GPU, no training, no re-runs. Reads the `gates` column that every run already wrote.

WHY THIS EXISTS, AND WHY IT COMES BEFORE ANY TRAINING FIX. `check_gate_health.py` reduces each
cell to pass/fail on two criteria, `spread >= 0.15` and `frac_shut <= 0.30`. That conflates
failures which are not the same thing and do not have the same cure:

  HELD        every quantile exactly 0.5 -- the warmup hold, `gate_warmup_epochs`. The gate was
              never released before the epoch early stopping selected. NOT a gate failure at all:
              model selection reached inside a window where the gate is pinned by construction.
              Fixed in the TRAINING LOOP, by forbidding selection before the hold ends.
  PINNED      near-constant across molecules at an extreme -- always on, or always off. The gate
              has stopped being a router and become a constant weight. Whether this is a defect
              depends entirely on whether the constant is the right answer.
  NARROW      spread below the threshold, but the quantiles are distinct and interior: it IS
              distinguishing molecules, over a narrow band. Fails the guard while working.
  MOSTLY SHUT spread is fine and the gate routes clearly, but it shuts the branch for most
              molecules. Routing, not degenerate -- and possibly correct, if the branch is weak.
  ROUTING     passes.

Only HELD is unambiguously a bug. NARROW and MOSTLY SHUT are the guard failing a gate that works.
PINNED is the interesting case and the classification alone does not settle it -- see the
dominance check in `scripts/branch_dominance.py`.

THE GUARD'S THRESHOLDS WERE CALIBRATED ON caco2_wang, which is also the one endpoint whose gate
benefit does not generalise (ninefold concentration, measured 2026-12-27). A guard derived from one
endpoint has the same transfer problem as anything else derived from it, so "five of six endpoints
fail" is as readily a statement about the guard as about the gate. This script separates the two by
describing behaviour instead of scoring it.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

PATHS = ("gnn", "lstm", "cnn", "descriptors")

HELD_TOLERANCE = 0.002  # how close to exactly 0.5 counts as the untouched hold
PINNED_EDGE = 0.05  # within this of 0 or 1 counts as an extreme
NARROW_SPREAD = 0.15  # the guard's MIN_SPREAD
MOSTLY_SHUT = 0.30  # the guard's MAX_FRAC_SHUT


def classify(p10: float, p50: float, p90: float, frac_open: float, frac_shut: float) -> str:
    """What is this gate doing? Order matters: HELD is checked before PINNED."""
    spread = p90 - p10
    at_half = all(abs(q - 0.5) <= HELD_TOLERANCE for q in (p10, p50, p90))
    if at_half and spread <= HELD_TOLERANCE:
        return "HELD"
    if spread < NARROW_SPREAD:
        if p10 >= 1.0 - PINNED_EDGE or frac_open >= 1.0 - PINNED_EDGE:
            return "PINNED OPEN"
        if p90 <= PINNED_EDGE or frac_shut >= 1.0 - PINNED_EDGE:
            return "PINNED SHUT"
        return "NARROW"
    if frac_shut > MOSTLY_SHUT:
        return "MOSTLY SHUT"
    return "ROUTING"


def cells(frame: pd.DataFrame) -> list[dict[str, object]]:
    out: list[dict[str, object]] = []
    for _, row in frame.sort_values(["dataset", "seed"]).iterrows():
        gates = json.loads(row["gates"])
        for path in PATHS:
            if f"gate_{path}_p10" not in gates:
                continue
            p10 = float(gates[f"gate_{path}_p10"])
            p50 = float(gates[f"gate_{path}_p50"])
            p90 = float(gates[f"gate_{path}_p90"])
            frac_open = float(gates[f"gate_{path}_frac_open"])
            frac_shut = float(gates[f"gate_{path}_frac_shut"])
            out.append(
                {
                    "dataset": str(row["dataset"]),
                    "seed": int(row["seed"]),
                    "path": path,
                    "p10": p10,
                    "p50": p50,
                    "p90": p90,
                    "spread": p90 - p10,
                    "frac_open": frac_open,
                    "frac_shut": frac_shut,
                    "verdict": classify(p10, p50, p90, frac_open, frac_shut),
                    "best_epoch": int(row["best_epoch"]) if "best_epoch" in row else -1,
                }
            )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Classify gate behaviour from records.")
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--endpoint", type=str, default=None)
    parser.add_argument("--per-cell", action="store_true", help="Print every cell, not a summary.")
    args = parser.parse_args(argv)

    if not args.results.is_file():
        print(f"no record at {args.results}", file=sys.stderr)
        return 2
    frame = pd.read_parquet(args.results)
    if args.endpoint:
        frame = frame[frame["dataset"] == args.endpoint]
    if frame.empty:
        print("no rows", file=sys.stderr)
        return 2
    if "gates" not in frame.columns:
        print("record has no `gates` column", file=sys.stderr)
        return 2

    rows = cells(frame)
    if not rows:
        print("no gate diagnostics in these rows", file=sys.stderr)
        return 2

    if args.per_cell:
        print(
            f"{'endpoint':30s} {'sd':>2s} {'branch':12s} {'p10':>6s} {'p50':>6s} {'p90':>6s} "
            f"{'spread':>7s} {'open':>6s} {'shut':>6s}  verdict"
        )
        for c in rows:
            print(
                f"{c['dataset']:30s} {c['seed']:>2d} {c['path']:12s} {c['p10']:6.3f} "
                f"{c['p50']:6.3f} {c['p90']:6.3f} {c['spread']:7.3f} {c['frac_open']:6.3f} "
                f"{c['frac_shut']:6.3f}  {c['verdict']}"
            )
        print()

    print("PER ENDPOINT -- how many of the 20 (seed, branch) cells land in each state")
    kinds = ["HELD", "PINNED OPEN", "PINNED SHUT", "NARROW", "MOSTLY SHUT", "ROUTING"]
    header = "  ".join(f"{k.split()[0][:5]:>5s}" if " " not in k else f"{k[:5]:>5s}" for k in kinds)
    print(f"  {'endpoint':30s} {header}   held seeds")
    for dataset in sorted({str(c['dataset']) for c in rows}):
        mine = [c for c in rows if c["dataset"] == dataset]
        count = Counter(str(c["verdict"]) for c in mine)
        held_seeds = sorted({int(c["seed"]) for c in mine if c["verdict"] == "HELD"})
        line = "  ".join(f"{count.get(k, 0):5d}" for k in kinds)
        print(f"  {dataset:30s} {line}   {held_seeds if held_seeds else ''}")

    print()
    print("OVERALL")
    total = Counter(str(c["verdict"]) for c in rows)
    for kind in kinds:
        n = total.get(kind, 0)
        if n:
            print(f"  {kind:12s} {n:4d} of {len(rows)}  ({n / len(rows):5.1%})")
    degenerate = total.get("HELD", 0) + total.get("PINNED OPEN", 0) + total.get("PINNED SHUT", 0)
    print()
    print(f"  genuinely near-constant (HELD + PINNED): {degenerate} of {len(rows)}")
    print(
        f"  routing but failed by the guard (NARROW + MOSTLY SHUT): "
        f"{total.get('NARROW', 0) + total.get('MOSTLY SHUT', 0)} of {len(rows)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
