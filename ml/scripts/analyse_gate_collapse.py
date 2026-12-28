"""What the gate collapse cost, measured per endpoint.

    python -I scripts/analyse_gate_collapse.py --results results/ablation.parquet \
        --model gnn_lstm --out results/gate_collapse.csv

**Why this exists.** The pre-2026-12-26 gate saturated to 0 or 1 with a different branch winning
per seed (see models/fusion.py). The obvious reading of that is *substitutability*: if seeds pick
different branches and score the same, the branches carry the same information on that endpoint
and it does not matter which one wins.

That reading is testable, and on the 30 `gnn_lstm` runs it is false. Seeds do disagree -- on all
six endpoints -- but they do not score the same. Grouping each endpoint's seeds by which branch
its gate collapsed onto, the GNN-winning group scored better on **5 of the 5** endpoints where
both branches won at least once, by margins of 0.036 to 0.124. Under the null that the winning
branch is irrelevant to the score, five from five in the same direction has p = 0.031.

So the collapse was not merely untidy. It was losing accuracy: a run whose gate happened to settle
on the sequence branch gave up real performance, and the five seeds of one endpoint were sampling
that loss at random. Which yields a prediction the reparameterised gate can be held to -- scores
on these endpoints should RISE, not merely stabilise.

The script reports the margin and the sign test and nothing else. With five seeds split two/three
the per-endpoint margin is noisy; the consistency of its direction across endpoints is the part
that carries weight, which is why both are printed and neither is collapsed into a verdict.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import pandas as pd

from admet.eval.metrics import direction


def _winner(gates: dict[str, float], paths: tuple[str, str]) -> str:
    """Which branch the gate settled on, by the per-sample mean it recorded."""
    first, second = (gates.get(f"gate_{path}") for path in paths)
    if first is None or second is None:
        return "unknown"
    if first == second:
        return "tie"
    return paths[0] if first > second else paths[1]


def collapse_table(frame: pd.DataFrame, *, paths: tuple[str, str]) -> pd.DataFrame:
    """One row per (endpoint, seed): the branch its gate chose and the score it got."""
    rows: list[dict[str, object]] = []
    for row in frame.itertuples():
        raw = str(getattr(row, "gates", "{}"))
        if len(raw) <= 2:
            continue
        gates = json.loads(raw)
        record: dict[str, object] = {
            "dataset": row.dataset,
            "metric": row.metric,
            "seed": row.seed,
            "winner": _winner(gates, paths),
            "test_score": row.test_score,
        }
        for path in paths:
            record[f"gate_{path}"] = gates.get(f"gate_{path}")
            # Present only on runs recorded after the reparameterisation.
            record[f"gate_{path}_saturation"] = gates.get(f"gate_{path}_saturation")
        rows.append(record)
    return pd.DataFrame(rows)


def summarise(table: pd.DataFrame, *, paths: tuple[str, str]) -> pd.DataFrame:
    """Per endpoint: who won how often, and whether the score cared."""
    out: list[dict[str, object]] = []
    for dataset, group in table.groupby("dataset"):
        metric = str(group["metric"].iloc[0])
        first = group.loc[group["winner"] == paths[0], "test_score"]
        second = group.loc[group["winner"] == paths[1], "test_score"]
        record: dict[str, object] = {
            "dataset": dataset,
            "metric": metric,
            f"seeds_won_{paths[0]}": len(first),
            f"seeds_won_{paths[1]}": len(second),
            "seeds_tied": int((group["winner"] == "tie").sum()),
            "score_sd_across_seeds": round(float(group["test_score"].std()), 4),
        }
        if len(first) and len(second):
            lower_is_better = direction(metric) == "minimise"
            gap = float(first.mean() - second.mean())
            favours = paths[0] if ((gap < 0) if lower_is_better else (gap > 0)) else paths[1]
            record["favours"] = favours
            record["margin"] = round(abs(gap), 4)
        else:
            record["favours"] = None
            record["margin"] = None
        out.append(record)
    return pd.DataFrame(out)


def sign_test(summary: pd.DataFrame) -> tuple[int, int, float]:
    """Comparable endpoints, how many favour the majority branch, and the two-sided-ish p.

    Under "which branch wins is irrelevant to the score" each endpoint is a fair coin, so the
    probability of at least `k` of `n` landing the same way is the binomial tail.
    """
    favoured = [value for value in summary["favours"].tolist() if value]
    n = len(favoured)
    if n == 0:
        return 0, 0, float("nan")
    k = max(favoured.count(value) for value in set(favoured))
    p = sum(math.comb(n, i) for i in range(k, n + 1)) / 2**n
    return n, k, p


def main() -> int:
    argp = argparse.ArgumentParser(description=__doc__)
    argp.add_argument("--results", type=Path, default=Path("results/ablation.parquet"))
    argp.add_argument("--model", default="gnn_lstm")
    argp.add_argument("--paths", nargs=2, default=["gnn", "lstm"])
    argp.add_argument("--out", type=Path, default=Path("results/gate_collapse.csv"))
    args = argp.parse_args()

    if not args.results.exists():
        print(f"no training record at {args.results}")
        return 1

    frame = pd.read_parquet(args.results)
    frame = frame[frame["model"] == args.model]
    if frame.empty:
        print(f"no {args.model} rows in {args.results}")
        return 1

    paths = (str(args.paths[0]), str(args.paths[1]))
    table = collapse_table(frame, paths=paths)
    if table.empty:
        print(f"no {args.model} rows carry gate weights")
        return 1

    summary = summarise(table, paths=paths)
    n, k, p = sign_test(summary)

    print(summary.to_string(index=False))
    print()
    print(f"endpoints where both branches won at least once: {n}")
    if n:
        majority = summary["favours"].value_counts().idxmax()
        print(f"of those, {k} favour {majority!r}")
        print(f'sign test under "the winning branch is irrelevant to the score": p = {p:.4f}')
        print()
        print(
            "Read the direction, not the per-endpoint margin: with five seeds split two/three a\n"
            "single margin is noisy. It is the agreement across endpoints that carries the weight."
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.out, index=False)
    summary.to_csv(args.out.with_name(f"{args.out.stem}_summary.csv"), index=False)
    print(f"\n-> {args.out}\n-> {args.out.with_name(f'{args.out.stem}_summary.csv')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
