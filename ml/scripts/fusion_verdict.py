#!/usr/bin/env python3
"""PRE-REGISTERED stopping condition for the fusion track.

Written 2026-12-27, BEFORE `fusion_all` produced a single row. At the time of writing it had zero
runs: the 8-endpoint sweep had just started on `dili`. Nothing here was chosen against a number.

    python scripts/fusion_verdict.py                    # from ml/
    python scripts/fusion_verdict.py --check-only       # same; this script only ever reads

Exit codes, because this script DECIDES and a decision needs distinct answers (CLAUDE.md 7a):

    0   FUSION PAYS            -- continue; run the 22-endpoint benchmark table for fusion_all
    5   FUSION DOES NOT PAY    -- stop; write it up as a negative result and declare ml/ done
    3   INSUFFICIENT DATA      -- not enough endpoints have finished to decide
    2   bad invocation

-------------------------------------------------------------------------------------------
THE QUESTION, AND WHY THIS CONFIGURATION ANSWERS IT

`fusion_all` is the only configuration carrying the descriptor/DNN branch, so it is the only one
that can test whether fusion beats the baseline. `gnn_lstm` fuses the GNN and the BiLSTM, both of
which lose to the plain fingerprint DNN on 22 endpoints out of 22, so its result -- whatever it is
-- cannot settle the project's central question. The conclusion rests here.

-------------------------------------------------------------------------------------------
THE DECISION, FIXED IN ADVANCE

Primary figure: the mean standardised effect of `fusion_all` against `dnn` across the
pre-registered 8 endpoints WITH `caco2_wang` EXCLUDED, leaving 7.

  effect >= +0.5 sd    FUSION PAYS. Continue, and run the benchmark table.
  effect <  +0.5 sd    FUSION DOES NOT PAY. Per CLAUDE.md 4 this is written up as a NEGATIVE
                       RESULT, not buried: ml/ is declared done and the work moves to the
                       serving layer.

**The awkward band resolves to STOP, and that is the point of fixing it now.** A small positive
effect -- say +0.2 sd, direction right, magnitude immaterial -- is the single most tempting
outcome, because it always supports "one more configuration". It is pre-registered as a stop. If
fusion needed three days of gate reparameterisation, a warmup, two retired metrics and a
hand-tuned learning-rate group to arrive at a fifth of a seed-width over a model that is a
fingerprint and two dense layers, the honest write-up is that it did not pay.

Why 0.5 sd: it is the materiality bar already in force in this project for a standardised effect
(WARMUP_MATERIAL_EFFECT in analyse_gate_outcome.py), adopted here unchanged rather than invented
for this decision, which is exactly the kind of choice that otherwise gets tuned to a result.

Why `caco2_wang` is out: it is the endpoint the gate was developed, probed and calibrated on over
three days, and in the 6-endpoint gnn_lstm comparison it returned +1.47 sd against +0.16 sd across
everything else -- a nine-fold concentration on the development endpoint, which is the signature
of fitting to it. Every gate aggregate in this project now holds it out as the primary figure.

Why standardised and not raw: the 8 endpoints are scored on mae, roc-auc, pr-auc and spearman, and
a mean of raw differences across four scales is not a quantity. Established 2026-12-25.

-------------------------------------------------------------------------------------------
WHAT WOULD MAKE THIS VERDICT WRONG, stated in advance

* `fusion_all` not having trained properly -- a collapsed gate, a dead branch, a config error.
  The gate health of the fusion runs is checked separately by check_gate_health.py, and a
  DOES NOT PAY verdict over a broken run is a statement about the bug, not about fusion.
* 7 endpoints is a small sample. A true effect of +0.5 sd would be detected here with moderate
  power, not high power. A verdict of DOES NOT PAY means "no effect large enough to matter was
  found on these 7", not "no effect exists".
* The baseline is this project's own `dnn`, not a published figure. That is deliberate -- it is
  the control built per CLAUDE.md 3 and measured under the identical protocol -- but it means this
  answers "does fusion beat our baseline", not "does fusion beat the field".
"""

from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from admet.eval.metrics import direction

# ---- pre-registered, 2026-12-27. Do not change these to fit a result. ----------------------
MATERIAL_EFFECT = 0.5
TUNING_ENDPOINT = "caco2_wang"
MIN_ENDPOINTS_TO_DECIDE = 6
SEEDS_REQUIRED = 5

EXIT_PAYS = 0
EXIT_DOES_NOT_PAY = 5
EXIT_INSUFFICIENT = 3


def _signed(metric: str) -> int:
    return -1 if direction(metric) == "minimise" else 1


def selection(path: Path) -> list[str]:
    """The pre-registered 8, read from the committed file rather than hardcoded here."""
    names = yaml.safe_load(path.read_text(encoding="utf-8"))["endpoints"]
    return [str(name) for name in names]


def compare(
    fusion: pd.DataFrame, baseline: pd.DataFrame, endpoints: list[str]
) -> dict[str, dict[str, float]]:
    """Per endpoint: fusion against baseline, standardised by the pooled per-seed sd."""
    out: dict[str, dict[str, float]] = {}
    for name in endpoints:
        lhs = baseline[baseline["dataset"] == name]["test_score"]
        rhs = fusion[fusion["dataset"] == name]["test_score"]
        if lhs.empty or rhs.empty:
            continue
        metric = str(baseline[baseline["dataset"] == name]["metric"].iloc[0])
        raw = _signed(metric) * (float(rhs.mean()) - float(lhs.mean()))
        sd_l = float(lhs.std(ddof=1)) if len(lhs) > 1 else 0.0
        sd_r = float(rhs.std(ddof=1)) if len(rhs) > 1 else 0.0
        pooled = ((sd_l**2 + sd_r**2) / 2) ** 0.5
        out[name] = {
            "metric_name": metric,  # kept as a string elsewhere; stored for the printout
            "raw_gain": raw,
            "pooled_sd": pooled,
            "effect": (raw / pooled) if pooled > 0 else float("nan"),
            "seeds_fusion": float(len(rhs)),
            "seeds_baseline": float(len(lhs)),
        }  # type: ignore[assignment]
    return out


def verdict(
    fusion: pd.DataFrame, baseline: pd.DataFrame, endpoints: list[str]
) -> tuple[str, list[str], dict[str, Any]]:
    """The pre-registered decision. Returns (verdict, reasons, measurements)."""
    held_out = [name for name in endpoints if name != TUNING_ENDPOINT]
    rows = compare(fusion, baseline, held_out)
    complete = {
        name: body
        for name, body in rows.items()
        if body["seeds_fusion"] >= SEEDS_REQUIRED and body["seeds_baseline"] >= SEEDS_REQUIRED
    }
    usable = [b["effect"] for b in complete.values() if b["effect"] == b["effect"]]
    mean_effect = statistics.mean(usable) if usable else float("nan")
    improved = sum(1 for e in usable if e > 0)

    measurements: dict[str, Any] = {
        "excluded": TUNING_ENDPOINT,
        "held_out": held_out,
        "rows": rows,
        "complete": sorted(complete),
        "missing": sorted(set(held_out) - set(complete)),
        "mean_effect": mean_effect,
        "improved": improved,
        "n": len(usable),
        "tuning_endpoint_row": compare(fusion, baseline, [TUNING_ENDPOINT]).get(TUNING_ENDPOINT),
    }

    if len(usable) < MIN_ENDPOINTS_TO_DECIDE:
        return (
            "INSUFFICIENT DATA",
            [
                f"{len(usable)} of {len(held_out)} held-out endpoints complete at "
                f"{SEEDS_REQUIRED} seeds; {MIN_ENDPOINTS_TO_DECIDE} are needed",
                f"still missing: {', '.join(measurements['missing']) or '(none)'}",
            ],
            measurements,
        )

    if mean_effect >= MATERIAL_EFFECT:
        return (
            "FUSION PAYS",
            [
                f"mean standardised effect {mean_effect:+.2f} sd >= {MATERIAL_EFFECT}",
                f"improved on {improved} of {len(usable)} held-out endpoints",
                "continue: run the 22-endpoint benchmark table for fusion_all",
            ],
            measurements,
        )

    reasons = [
        f"mean standardised effect {mean_effect:+.2f} sd < {MATERIAL_EFFECT}",
        f"improved on {improved} of {len(usable)} held-out endpoints",
    ]
    if mean_effect > 0:
        reasons.append(
            "the direction is right and the magnitude is immaterial. This band was "
            "PRE-REGISTERED as a stop, because it is the outcome that always argues for one "
            "more configuration"
        )
    reasons.append(
        "STOP: write fusion up as a negative result per CLAUDE.md 4, declare ml/ done, "
        "move to the serving layer"
    )
    return "FUSION DOES NOT PAY", reasons, measurements


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pre-registered fusion stopping condition.")
    parser.add_argument("--results-dir", type=Path, default=Path("results"))
    parser.add_argument("--fusion", type=Path, default=None)
    parser.add_argument("--baseline", type=Path, default=None)
    parser.add_argument("--baseline-model", default="dnn")
    parser.add_argument(
        "--selection", type=Path, default=Path("configs/sweep/architecture_8.yaml")
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="No effect; this script only ever reads. Accepted so the habit is uniform.",
    )
    args = parser.parse_args(argv)

    fusion_path = args.fusion or args.results_dir / "ablation_fusion_all_scratch.parquet"
    baseline_path = args.baseline or args.results_dir / "ablation.parquet"

    if not args.selection.is_file():
        print(f"no pre-registered selection at {args.selection}", file=sys.stderr)
        return 2
    if not baseline_path.is_file():
        print(f"no baseline record at {baseline_path}", file=sys.stderr)
        return 2
    endpoints = selection(args.selection)

    if not fusion_path.is_file():
        print(f"fusion_all has not written a record yet ({fusion_path}).")
        print("The criterion above is fixed and will be applied unchanged when it lands.")
        return EXIT_INSUFFICIENT

    fusion = pd.read_parquet(fusion_path)
    baseline_all = pd.read_parquet(baseline_path)
    baseline = baseline_all[baseline_all["model"] == args.baseline_model]
    if baseline.empty:
        print(f"no '{args.baseline_model}' rows in {baseline_path}", file=sys.stderr)
        return 2

    outcome, reasons, measurements = verdict(fusion, baseline, endpoints)

    print(f"fusion   : {fusion_path}  ({len(fusion)} rows)")
    print(f"baseline : {baseline_path}  model={args.baseline_model} ({len(baseline)} rows)")
    print(f"excluded : {measurements['excluded']} (the endpoint the gate was built on)")
    print()
    print(f"{'endpoint':32s} {'metric':9s} {'raw':>9s} {'pooled sd':>10s} {'effect':>9s}")
    for name in measurements["held_out"]:
        body = measurements["rows"].get(name)
        if body is None:
            print(f"{name:32s} {'-':9s} {'-':>9s} {'-':>10s} {'pending':>9s}")
            continue
        print(
            f"{name:32s} {body['metric_name']!s:9s} {body['raw_gain']:+9.4f} "
            f"{body['pooled_sd']:10.4f} {body['effect']:+9.2f}"
        )
    print()
    print("PRIMARY FIGURE -- standardised, tuning endpoint excluded")
    print(f"  endpoints   : {measurements['n']} of {len(measurements['held_out'])}")
    print(f"  mean effect : {measurements['mean_effect']:+.2f} sd  (material >= {MATERIAL_EFFECT})")
    print(f"  improved    : {measurements['improved']}/{measurements['n']}")
    row = measurements["tuning_endpoint_row"]
    if row is not None:
        print(f"  for contrast, {TUNING_ENDPOINT} alone: {row['effect']:+.2f} sd (NOT averaged in)")
    print()
    print(f"VERDICT: {outcome}")
    for reason in reasons:
        print(f"  - {reason}")

    return {
        "FUSION PAYS": EXIT_PAYS,
        "FUSION DOES NOT PAY": EXIT_DOES_NOT_PAY,
        "INSUFFICIENT DATA": EXIT_INSUFFICIENT,
    }[outcome]


if __name__ == "__main__":
    raise SystemExit(main())
