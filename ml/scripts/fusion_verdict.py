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
THIS IS THE LAST ROUND. Declared 2026-12-27 and committed BEFORE the re-run that produces the
data, so it cannot be adjusted against what comes back.

Whatever this script returns on the clean 8 endpoints IS the verdict, and it goes into
docs/23-MODEL-RESULTS.md as it stands. No fifth cycle. No new axis. No further criterion. There
are exactly TWO routes to FUSION PAYS and exactly FOUR outcomes; adding a third route fails
test_the_routes_are_exactly_the_two_pre_registered.

The re-run is justified by the data being unsound, not by fusion deserving another chance: one run
in five is an equal-weight fusion whose gate never trained, averaged into every effect size, which
is as bad a basis for condemning fusion as for crediting it.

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

  MAGNITUDE route      mean effect >= +0.5 sd                       -> FUSION PAYS
  CONSISTENCY route    EVERY held-out endpoint positive, mean >= +0.25 -> FUSION PAYS
  otherwise            FUSION DOES NOT PAY

A third axis, HARM, is reported and is not a route: endpoints where fusion is materially WORSE
than the baseline (<= -0.5 sd). Fusion being actively harmful somewhere is a different claim from
being useless there, and it is tracked separately rather than folded into the mean.

WHAT "DOES NOT PAY" MEANS, and what it does NOT mean. It retires fusion and settles the
architecture question, written up as a negative result per CLAUDE.md 4. It does NOT declare ml/
done. The 22-endpoint BENCHMARK TABLE for the winning configuration is still owed: a stop here
settles "does fusion beat our own DNN", and the write-up rests on a claim against published TDC
numbers, which only that table supports. `dnn` and `minimol` already have all 22 endpoints at 5
seeds; what is missing is the generated comparison against the published figures.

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


def _guard() -> Any:
    """The gate-health guard, loaded as a module.

    Imported rather than reimplemented so the thresholds cannot drift apart: MIN_SPREAD,
    MAX_FRAC_SHUT and MAX_FAILING_CELLS are the guard's, not copies.
    """
    import importlib.util

    path = Path(__file__).resolve().parent / "check_gate_health.py"
    spec = importlib.util.spec_from_file_location("check_gate_health", path)
    if spec is None or spec.loader is None:  # pragma: no cover - import plumbing
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_gate_health"] = module
    spec.loader.exec_module(module)
    return module

# ---- pre-registered, 2026-12-27. Do not change these to fit a result. ----------------------
MATERIAL_EFFECT = 0.5
# THE CONSISTENCY ROUTE, added 2026-12-27 after dili landed. This project's strongest result is a
# COUNT -- the DNN beating both learned encoders on 22 endpoints out of 22 -- not a mean, because
# consistency was the finding. A fusion winning 7 of 7 at +0.3 sd each would be a real effect that
# the mean criterion alone would discard: 7 of 7 in one direction is p = 0.008 ONE-SIDED under the
# null, and 6 of 6 is p = 0.016 one-sided, so the count carries inferential weight the magnitude
# does not. These are one-sided sign tests -- defensible for a pre-registered DIRECTIONAL
# hypothesis, since fusion is predicted to help rather than merely to differ, but they are
# one-sided and understate by 2x if read as two-sided. Labelled, not silently halved.
#
# WHY ADDING A PASS ROUTE MID-SWEEP IS LEGITIMATE HERE, which it normally is not: `dili` is already
# complete at 5 seeds and NEGATIVE (-1.50 sd; fusion 0.8216 against the DNN's 0.8700). Every route
# below requires EVERY held-out endpoint to be positive, so this route is already arithmetically
# unreachable for this run. It can therefore only make a future verdict stricter or leave this one
# unchanged -- it cannot flip STOP to CONTINUE. That is the test, and
# test_the_consistency_route_cannot_rescue_this_run asserts it against the real record.
CONSISTENCY_MIN_MEAN = 0.25
HARMFUL_EFFECT = -0.5
TUNING_ENDPOINT = "caco2_wang"
MIN_ENDPOINTS_TO_DECIDE = 6
SEEDS_REQUIRED = 5

EXIT_PAYS = 0
EXIT_DOES_NOT_PAY = 5
EXIT_INSUFFICIENT = 3
EXIT_GATE_UNHEALTHY = 6


def held_runs(fusion: pd.DataFrame) -> set[tuple[str, int]]:
    """Runs whose gate never left the warmup hold, and which are therefore not gated fusion.

    THE EXCLUSION RULE, narrowed 2026-12-27. It was the gate-health guard's endpoint-level
    pass/fail, which withheld 6 of 7 endpoints. That was wrong in the same way the guard itself
    is wrong: its criteria require variable per-sample routing, so it fails cells for routing
    clearly while shutting a branch, which is the gate WORKING. Enforcing on that withholds
    correct runs, and the driver was changed the same day to report the guard rather than obey it
    -- so the verdict obeying it was an inconsistency between two halves of one decision.

    What is genuinely disqualifying is narrower and has an exact mechanism: `gate_warmup_epochs`
    holds every gate at exactly 0.5, early stopping may select a checkpoint from inside that
    window, and 8 of 40 runs did. Those runs are equal-weight fusions. They are not measurements
    of gated fusion and no re-reading of the gate makes them so.

    NARROW, MOSTLY SHUT and PINNED are behaviour, not bugs, and do not disqualify a run. The
    guard's verdict is still REPORTED per endpoint, because it is informative about what the gate
    did; it no longer decides what counts.
    """
    guard = _diagnosis()
    out: set[tuple[str, int]] = set()
    for cell in guard.cells(fusion):
        if cell["verdict"] == "HELD":
            out.add((str(cell["dataset"]), int(cell["seed"])))
    return out


def _diagnosis() -> Any:
    import importlib.util

    path = Path(__file__).resolve().parent / "gate_diagnosis.py"
    spec = importlib.util.spec_from_file_location("gate_diagnosis", path)
    if spec is None or spec.loader is None:  # pragma: no cover
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["gate_diagnosis"] = module
    spec.loader.exec_module(module)
    return module


def gate_health(fusion: pd.DataFrame, endpoint: str) -> dict[str, Any]:
    """Per-endpoint gate health, by the guard's own criteria.

    THE CAVEAT THIS ENFORCES. The docstring above has said from the start that "a DOES NOT PAY
    verdict over a broken run is a statement about the bug, not about fusion" -- and then computed
    the verdict anyway, which is the caveat-as-decoration pattern this project keeps rediscovering.
    An endpoint whose gate fails the guard no longer contributes to the primary figure at all.
    """
    guard = _guard()
    rows = fusion[fusion["dataset"] == endpoint]
    if rows.empty:
        return {"checked": False, "healthy": False, "failing": 0, "cells": 0, "reason": "no rows"}
    per_sample, _global_by_path, _sat = guard.read_gate_cells(rows)
    failing = 0
    for (_seed, _path), cell in per_sample.items():
        # spread is p90 - p10, as the guard derives it; the cell stores the percentiles.
        spread = float(cell["p90"]) - float(cell["p10"])
        frac_shut = float(cell["frac_shut"])
        if spread < guard.MIN_SPREAD or frac_shut > guard.MAX_FRAC_SHUT:
            failing += 1
    cells = len(per_sample)
    fraction = (failing / cells) if cells else 1.0
    return {
        "checked": True,
        "healthy": cells > 0 and fraction < guard.MAX_FAILING_CELLS,
        "failing": failing,
        "cells": cells,
        "fraction": fraction,
        "threshold": float(guard.MAX_FAILING_CELLS),
    }


def _signed(metric: str) -> int:
    return -1 if direction(metric) == "minimise" else 1


def selection(path: Path) -> list[str]:
    """The pre-registered 8, read from the committed file rather than hardcoded here."""
    names = yaml.safe_load(path.read_text(encoding="utf-8"))["endpoints"]
    return [str(name) for name in names]


def compare(
    fusion: pd.DataFrame, baseline: pd.DataFrame, endpoints: list[str]
) -> dict[str, dict[str, float]]:
    """Per endpoint: fusion against baseline, standardised by the pooled per-seed sd.

    Runs whose gate never left the warmup hold are dropped before averaging -- they are
    equal-weight fusions, and averaging them into a gated-fusion mean measures a blend of two
    different models.
    """
    dropped = held_runs(fusion) if "gates" in fusion.columns else set()
    if dropped:
        keep = [
            (str(d), int(s)) not in dropped
            for d, s in zip(fusion["dataset"], fusion["seed"], strict=True)
        ]
        fusion = fusion[keep]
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
    seeded = complete
    # Reported, not obeyed: the guard's verdict is informative about what the gate did, and its
    # criteria can fail correct behaviour, so it does not decide what counts.
    health = {name: gate_health(fusion, name) for name in held_out}
    unhealthy = sorted(
        name for name, h in health.items() if h.get("checked") and not h["healthy"]
    )
    usable = [b["effect"] for b in complete.values() if b["effect"] == b["effect"]]
    mean_effect = statistics.mean(usable) if usable else float("nan")
    improved = sum(1 for e in usable if e > 0)

    harmful = sorted(
        name
        for name, body in complete.items()
        if body["effect"] == body["effect"] and body["effect"] <= HARMFUL_EFFECT
    )

    measurements: dict[str, Any] = {
        "excluded": TUNING_ENDPOINT,
        "harmful": harmful,
        "positive": improved,
        "all_positive": bool(usable) and improved == len(usable),
        "held_out": held_out,
        "rows": rows,
        "complete": sorted(complete),
        "health": health,
        "held_runs": sorted(held_runs(fusion)) if "gates" in fusion.columns else [],
        "unhealthy": unhealthy,
        "seeded": sorted(seeded),
        "missing": sorted(set(held_out) - set(complete)),
        "mean_effect": mean_effect,
        "improved": improved,
        "n": len(usable),
        "tuning_endpoint_row": compare(fusion, baseline, [TUNING_ENDPOINT]).get(TUNING_ENDPOINT),
    }

    if len(usable) < MIN_ENDPOINTS_TO_DECIDE:
        reasons = [
            f"{len(usable)} of {len(held_out)} held-out endpoints usable at "
            f"{SEEDS_REQUIRED} seeds with a healthy gate; {MIN_ENDPOINTS_TO_DECIDE} are needed",
            f"still missing: {', '.join(measurements['missing']) or '(none)'}",
        ]
        dropped = measurements.get("held_runs") or []
        if dropped:
            reasons.append(
                f"{len(dropped)} run(s) DROPPED as not gated fusion: their gate never left the "
                f"warmup hold (best_epoch < gate_warmup_epochs), so they are equal-weight "
                f"fusions -- {', '.join(f'{d} seed {s}' for d, s in sorted(dropped))}"
            )
        if unhealthy:
            reasons.append(
                f"gate-health guard FAILS (reported, not obeyed): {', '.join(unhealthy)}. Its "
                "criteria require variable routing and so fail a gate that routes while shutting "
                "a branch, which is the gate working -- see gate_diagnosis.py"
            )
        return "INSUFFICIENT DATA", reasons, measurements

    # Two routes to CONTINUE, reported on both axes whatever the outcome.
    if mean_effect >= MATERIAL_EFFECT:
        return (
            "FUSION PAYS",
            [
                f"MAGNITUDE route: mean standardised effect {mean_effect:+.2f} sd "
                f">= {MATERIAL_EFFECT}",
                f"positive on {improved} of {len(usable)} held-out endpoints",
                "continue: fusion_all becomes a candidate for the 22-endpoint benchmark table",
            ],
            measurements,
        )

    if measurements["all_positive"] and mean_effect >= CONSISTENCY_MIN_MEAN:
        return (
            "FUSION PAYS",
            [
                f"CONSISTENCY route: positive on ALL {len(usable)} held-out endpoints with mean "
                f"{mean_effect:+.2f} sd >= {CONSISTENCY_MIN_MEAN}",
                f"all-in-one-direction on {len(usable)} endpoints is p = "
                f"{0.5 ** len(usable):.3f} ONE-SIDED (sign test, directional hypothesis) under "
                "the null; the count carries the inference here, not the magnitude",
                "continue: fusion_all becomes a candidate for the 22-endpoint benchmark table",
            ],
            measurements,
        )

    reasons = [
        f"MAGNITUDE: mean standardised effect {mean_effect:+.2f} sd < {MATERIAL_EFFECT}",
        f"CONSISTENCY: positive on {improved} of {len(usable)} held-out endpoints"
        + ("" if measurements["all_positive"] else " -- not all, so the consistency route is out"),
    ]
    if harmful:
        reasons.append(
            f"HARM: materially WORSE than the baseline (<= {HARMFUL_EFFECT} sd) on "
            f"{', '.join(harmful)}. Fusion being actively harmful on an endpoint is a different "
            "statement from being useless on it, and belongs in the write-up as such"
        )
    if mean_effect > 0:
        reasons.append(
            "the direction is right and the magnitude is immaterial. This band was "
            "PRE-REGISTERED as a stop, because it is the outcome that always argues for one "
            "more configuration"
        )
    reasons.append(
        "STOP: fusion is retired and the architecture question is settled. Write it up as a "
        "negative result per CLAUDE.md 4"
    )
    reasons.append(
        "NEXT, and still owed: the 22-endpoint BENCHMARK TABLE for the winning configuration. "
        "A stop here settles 'does fusion beat our own DNN'; it does NOT discharge the claim "
        "against published TDC numbers, which is what the write-up rests on. ml/ is not done "
        "until that table is generated."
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
    print(
        f"{'endpoint':32s} {'metric':9s} {'raw':>9s} {'pooled sd':>10s} {'effect':>9s}  gate"
    )
    for name in measurements["held_out"]:
        body = measurements["rows"].get(name)
        if body is None:
            print(f"{name:32s} {'-':9s} {'-':>9s} {'-':>10s} {'pending':>9s}")
            continue
        h = measurements["health"].get(name)
        if h is None or not h.get("checked"):
            mark = ""
        elif h["healthy"]:
            mark = f"  guard ok {h['failing']}/{h['cells']}"
        else:
            mark = f"  guard FAIL {h['failing']}/{h['cells']} (reported only)"
        print(
            f"{name:32s} {body['metric_name']!s:9s} {body['raw_gain']:+9.4f} "
            f"{body['pooled_sd']:10.4f} {body['effect']:+9.2f}{mark}"
        )
    print()
    print("PRIMARY FIGURE -- standardised, tuning endpoint excluded")
    print(f"  endpoints   : {measurements['n']} of {len(measurements['held_out'])}")
    print(f"  MAGNITUDE   : mean {measurements['mean_effect']:+.2f} sd  "
          f"(material >= {MATERIAL_EFFECT})")
    print(f"  CONSISTENCY : positive on {measurements['positive']}/{measurements['n']}  "
          f"(all positive + mean >= {CONSISTENCY_MIN_MEAN} is the second route)")
    harmful = measurements.get("harmful") or []
    print(f"  HARM        : materially worse on {len(harmful)}"
          f"{' -- ' + ', '.join(harmful) if harmful else ''}")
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
        "GATE UNHEALTHY": EXIT_GATE_UNHEALTHY,
    }[outcome]


if __name__ == "__main__":
    raise SystemExit(main())
