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

FLAGGED 2026-12-27, NOT FIXED: 0.0671 is not a quantity. It averages margins on three scales --

    ames                    roc-auc    0.0418      by metric:  roc-auc   0.0407  (n=2)
    bbb_martins             roc-auc    0.0397                  mae       0.0754  (n=1)
    caco2_wang              mae        0.0754                  spearman  0.0910  (n=2)
    clearance_hepatocyte_az spearman   0.1238
    clearance_microsome_az  spearman   0.0582

-- and a MAE margin, an AUROC margin and a Spearman margin are not the same kind of number. The
headline figure is largely an artefact of which metrics are in the set of six: five AUROC endpoints
and one Spearman would have produced a materially lower "expected gain" with nothing about the gate
having changed.

This PROPAGATES into the threshold. 0.0376 = 0.0671 x 0.560 inherits it, and CONFIRM_MIN_GAIN was
set as roughly half of 0.0376 -- so the pre-registered threshold is itself derived from a
non-quantity, not merely applied to one. Read any CONFIRMS or REFUTES with that in mind.

Left standing on purpose: it is pinned by
test_the_thresholds_are_the_ones_that_were_pre_registered, and a criterion is not edited while the
sweep it will judge is running. The replacement form is specified and tested below for the warmup
criterion: standardise each endpoint's gain by that endpoint's own pooled per-seed sd. Any future
criterion in this project uses that form; this one is read honestly instead.

WHICH WAY THE EDIT WOULD CUT, computed 2026-12-27 rather than assumed. An earlier version of this
note said the correction ran "in the direction that makes a confirmation easier to reach". That was
asserted and is wrong. Per-endpoint, the raw-equivalent of a 0.5 sd threshold against the 0.020 in
force:

    ames                    sd 0.0253 -> 0.0127   more permissive
    bbb_martins             sd 0.0244 -> 0.0122   more permissive
    bioavailability_ma      sd 0.0580 -> 0.0290   STRICTER
    caco2_wang              sd 0.0426 -> 0.0213   STRICTER
    clearance_hepatocyte_az sd 0.1267 -> 0.0633   STRICTER
    clearance_microsome_az  sd 0.0611 -> 0.0306   STRICTER

Under equal raw gain on every endpoint the standardised criterion fires at g >= 0.0206 against the
raw 0.0200, marginally stricter. But that assumption will not hold -- real gains differ per endpoint
and standardising is MORE PERMISSIVE on ames and bbb_martins, so a result concentrated on those two
passes standardised and fails raw. Which criterion is looser therefore depends on gains that have
not arrived, and IS NOT DETERMINABLE IN ADVANCE. Standardising redistributes strictness toward the
high-variance endpoints rather than loosening or tightening uniformly; that is its purpose.

That unknowability is why the threshold stays. The pre-registration rule is asymmetric: it exists
to prevent OUTCOME-DRIVEN LOOSENING, not to freeze criteria on principle. Were the correction
demonstrably stricter in every case the objection would not apply and the fix would be an
improvement worth making mid-flight. It is not demonstrable, so the edit cannot be distinguished
from one that happens to help the result -- and an edit that cannot be distinguished from
outcome-driven is treated as outcome-driven.

-------------------------------------------------------------------------------------------
SCOPE: WHAT THE gnn_lstm SWEEP CAN AND CANNOT ANSWER

Declared 2026-12-27, before the 22-endpoint sweep was launched, because the earlier framing of it
was wrong in a way that would have over-read the result.

`gnn_lstm` fuses the GNN branch and the BiLSTM branch. Wave 1 established that BOTH of those lose
to the plain fingerprint DNN on 22 endpoints out of 22 (see docs/23-MODEL-RESULTS.md). The DNN is
not in this configuration at all.

  ANSWERS      "do two individually weaker branches combine into something better than either of
               them alone?" -- a genuine mechanism question about whether the gate's routing adds
               anything over its own inputs.

  DOES NOT     "does fusion beat the DNN?", and therefore does not settle whether fusion is worth
  ANSWER       keeping in the project. Only `fusion_all`, which carries the descriptor/DNN branch,
               can answer that. The project's conclusion about fusion rests on that configuration,
               not on this one.

So a REFUTES here means the gate buys nothing *on top of two weak branches*. It does not license
"fusion does not work". A CONFIRMS here does not license "fusion beats the baseline" either: a
fused pair of weak branches can beat both of them and still sit below the DNN.

-------------------------------------------------------------------------------------------
THE SECOND PRE-REGISTERED QUESTION: DOES THE WARMUP ITSELF PAY?

Declared 2026-12-27, before the sweep, for the same reason as everything above it.

The gate work came in two steps and they must not be conflated:

  pregate   -> prewarmup   the REPARAMETERISATION (zero-init logits, 10x gate lr, no weight decay
                           on the gate, entropy and logit penalties, branch dropout, global gate).
                           Measured on caco2_wang: 0.4169 -> 0.3497 mae, a gain of 0.0672 with
                           5 of 5 seeds improved -- outside the per-seed spread of ~0.035.

  prewarmup -> warmup      the GATE WARMUP plus batch-mean entropy, added to stop seed 2's early
                           collapse. Measured on caco2_wang: 0.3497 -> 0.3597 mae, a LOSS of
                           0.0101 with 3 of 5 seeds improved -- inside the seed spread, one
                           endpoint, and roughly a sixth of the reparameterisation's effect.

**The second comparison must not be reported as though it were the first.** The reparameterisation
bought 0.067; the warmup is the small, currently neutral-to-negative increment on top of it.

What the warmup actually claims is NOT a better mean. It claims that no seed collapses early, which
is a statement about the worst case. Judging it on the mean alone tests it against a claim it never
made. So the criterion below judges both: whether the collapse it targets is gone, and separately
what that cost or bought on score.

The effect threshold is expressed in units of each endpoint's own pooled per-seed sd rather than in
raw metric units. The six overlapping endpoints are scored on mae, roc-auc and spearman, and a mean
of raw differences across those three scales is not a meaningful quantity. (The older
CONFIRM_MIN_GAIN above does average raw differences across those scales. That is a known weakness,
left standing because it was pre-registered and is pinned by a test; changing it after seeing a
result is the exact move pre-registration exists to prevent. It is recorded here, not fixed here.)

DATA LIMITATION, stated before the numbers: the `prewarmup` arm was only ever run on caco2_wang --
5 rows, 1 endpoint. The 22-endpoint sweep runs the `warmup` arm. Until a `prewarmup` arm exists on
at least MIN_ENDPOINTS_TO_JUDGE endpoints, this criterion returns INSUFFICIENT DATA by design, for
the same reason the single-endpoint probe could not return CONFIRMS. Answering it requires an
explicit re-run of the 6 overlapping endpoints with gate_warmup_epochs: 0.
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
# WARMUP vs PREWARMUP, in units of each endpoint's own pooled per-seed sd. 0.5 sd is the
# conventional "medium" effect and is derived here, not guessed: with 5 seeds an arm, the paired
# difference of two means carries about 0.63 sd of noise, and averaging over the 6 overlapping
# endpoints brings that to about 0.26 sd, so 0.5 sd is roughly two standard errors of the
# quantity being thresholded. Declared 2026-12-27 before the sweep.
WARMUP_MATERIAL_EFFECT = 0.5
# The endpoint the gate was DEVELOPED on. The reparameterisation, the warmup, the entropy form and
# every threshold in this file and in check_gate_health.py were built and probed against
# caco2_wang across three days. On the 6-endpoint comparison it carried +1.47 sd against a +0.38 sd
# mean; excluding it the mean falls to +0.16 sd on 3 of 5. That concentration on the development
# endpoint is the signature of fitting to it, so from 2026-12-27 every gate aggregate is reported
# PRIMARILY with it excluded. Including it is the sensitivity check, not the other way round.
TUNING_ENDPOINT = "caco2_wang"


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


def standardised_gains(before: pd.DataFrame, after: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Per endpoint: the score change in units of that endpoint's own pooled per-seed sd.

    Raw differences cannot be averaged across these six endpoints -- they are scored on mae,
    roc-auc and spearman. Dividing by the endpoint's own seed noise makes them commensurable and
    expresses the result as "how many seed-widths did this move", which is the question anyway.
    """
    out: dict[str, dict[str, float]] = {}
    for name in sorted(set(before["dataset"]) & set(after["dataset"])):
        lhs = before[before["dataset"] == name]["test_score"]
        rhs = after[after["dataset"] == name]["test_score"]
        metric = str(before[before["dataset"] == name]["metric"].iloc[0])
        raw = _signed(metric) * (float(rhs.mean()) - float(lhs.mean()))
        sd_l = float(lhs.std(ddof=1)) if len(lhs) > 1 else 0.0
        sd_r = float(rhs.std(ddof=1)) if len(rhs) > 1 else 0.0
        pooled = ((sd_l**2 + sd_r**2) / 2) ** 0.5
        out[name] = {
            "raw_gain": raw,
            "pooled_sd": pooled,
            "effect": (raw / pooled) if pooled > 0 else float("nan"),
            "seeds_before": float(len(lhs)),
            "seeds_after": float(len(rhs)),
        }
    return out


def primary_effect(before: pd.DataFrame, after: pd.DataFrame) -> dict[str, Any]:
    """THE figure for any gate claim: standardised, with the tuning endpoint excluded.

    Two things are deliberately not in this number.

    `caco2_wang` is out because the gate was built against it. An intervention measured on its own
    development endpoint is not measured, and the 6-endpoint comparison showed exactly the
    concentration that warns of it: +1.47 sd there against +0.16 sd across the rest.

    Raw metric differences are out because the compared endpoints are scored on mae, roc-auc,
    pr-auc and spearman, and a mean across those scales is not a quantity -- established here on
    2026-12-27 and the reason the pre-registered CONFIRM_MIN_GAIN comparison is recorded below as
    a matter of record rather than quoted as a result.
    """
    effects = standardised_gains(before, after)
    held_out = {k: v for k, v in effects.items() if k != TUNING_ENDPOINT}
    usable = [v["effect"] for v in held_out.values() if v["effect"] == v["effect"]]
    improved = sum(1 for e in usable if e > 0)
    return {
        "excluded": TUNING_ENDPOINT if TUNING_ENDPOINT in effects else None,
        "endpoints": sorted(held_out),
        "effects": held_out,
        "mean_effect": statistics.mean(usable) if usable else float("nan"),
        "improved": improved,
        "n": len(usable),
        "tuning_effect": effects.get(TUNING_ENDPOINT, {}).get("effect", float("nan")),
    }


def warmup_verdict(
    prewarmup: pd.DataFrame, warmup: pd.DataFrame
) -> tuple[str, list[str], dict[str, Any]]:
    """PRE-REGISTERED 2026-12-27: did the gate warmup pay for itself?

    Judged on two axes, because the warmup's claim is about the worst case and not about the mean:

      collapse  the (seed, path) cells failing the routing thresholds must FALL. This is the thing
                the warmup was added to do.
      score     the standardised mean effect, which decides whether removing the collapse cost
                anything.

      PAYS         collapse down, effect >= +0.5 sd
      FREE         collapse down, |effect| < 0.5 sd  -- keep it; it fixes the tail for nothing
      COSTS        collapse down, effect <= -0.5 sd  -- a real trade-off, needs a decision
      INEFFECTIVE  collapse NOT down: it did not do the thing it was for, whatever the score did
    """
    effects = standardised_gains(prewarmup, warmup)
    before_stats = gate_statistics(prewarmup)
    after_stats = gate_statistics(warmup)
    finite = [e["effect"] for e in effects.values() if e["effect"] == e["effect"]]
    mean_effect = statistics.mean(finite) if finite else float("nan")

    measurements: dict[str, Any] = {
        "effects": effects,
        "mean_effect": mean_effect,
        "failing_before": before_stats["failing_fraction"],
        "failing_after": after_stats["failing_fraction"],
        "failing_cells_after": after_stats["failing_cells"],
    }

    if not effects:
        return ("NO DATA", ["no endpoint appears in both arms"], measurements)

    if len(effects) < MIN_ENDPOINTS_TO_JUDGE:
        return (
            "INSUFFICIENT DATA",
            [
                f"the prewarmup arm covers {len(effects)} endpoint(s) "
                f"({', '.join(effects)}); {MIN_ENDPOINTS_TO_JUDGE} are needed",
                "the prewarmup arm was only ever run on caco2_wang. Answering this needs an "
                "explicit re-run of the 6 overlapping endpoints at gate_warmup_epochs: 0",
                f"the numbers so far: mean standardised effect {mean_effect:+.2f} sd",
            ],
            measurements,
        )

    collapse_fell = after_stats["failing_fraction"] < before_stats["failing_fraction"]
    reasons = [
        f"failing cells {before_stats['failing_fraction']:.0%} -> "
        f"{after_stats['failing_fraction']:.0%}",
        f"mean standardised effect {mean_effect:+.2f} sd "
        f"(material at +/-{WARMUP_MATERIAL_EFFECT})",
    ]
    if not collapse_fell:
        reasons.append("the warmup did not reduce the collapse it was added to prevent")
        return "INEFFECTIVE", reasons, measurements
    if mean_effect >= WARMUP_MATERIAL_EFFECT:
        return "PAYS", reasons, measurements
    if mean_effect <= -WARMUP_MATERIAL_EFFECT:
        reasons.append("removing the collapse cost score: this is a trade-off, not a free fix")
        return "COSTS", reasons, measurements
    reasons.append("the collapse is gone and the score did not move materially either way")
    return "FREE", reasons, measurements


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
    parser.add_argument(
        "--prewarmup",
        type=Path,
        default=Path("results/ablation_gnn_lstm_prewarmup.parquet"),
        help="the reparameterised-but-not-warmed-up arm, for the second pre-registered question",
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
    primary = primary_effect(pre, post)
    print("PRIMARY FIGURE -- standardised, tuning endpoint excluded")
    print(f"  excluded        : {primary['excluded']} (the endpoint the gate was built on)")
    print(f"  endpoints       : {primary['n']}  {', '.join(primary['endpoints'])}")
    print(f"  mean effect     : {primary['mean_effect']:+.2f} sd")
    print(f"  improved        : {primary['improved']}/{primary['n']}")
    print(f"  for contrast, {primary['excluded']} alone: {primary['tuning_effect']:+.2f} sd")
    print()
    print(
        f"routing        : {measurements['total_cells'] - len(measurements['failing_cells'])}"
        f"/{measurements['total_cells']} cells  "
        f"(halt at >= {MAX_FAILING_CELLS:.0%} failing)"
    )
    print(f"mean saturation: {measurements['mean_saturation']:.4f}  (reported, not a criterion)")
    print(f"cross-seed sd  : {measurements['cross_seed_sd']:.4f}  (must be < {MAX_CROSS_SEED_SD})")
    print(f"global gates   : {measurements['global_gates']}")
    print()
    print(f"VERDICT (pre-registered criterion): {outcome}")
    for reason in reasons:
        print(f"  - {reason}")
    print()
    print("The verdict above is recorded because it was pre-registered. Its mean gain averages")
    print("mae, roc-auc, pr-auc and spearman differences, which is not a quantity, so that")
    print("number is NOT quoted as a result -- not even as a near miss, which would lend it a")
    print("credibility it does not have. The PRIMARY FIGURE at the top is the one that counts.")
    print()
    print("This is the causal test. The pre-fix 5/5, p=0.031 result is correlational: it groups")
    print("seeds by which branch won, which conditions on an outcome.")
    print()
    print("SCOPE: gnn_lstm fuses two branches that BOTH lose to the DNN on 22/22. This answers")
    print("whether two weak branches combine into something better than either -- NOT whether")
    print("fusion beats the DNN, which only fusion_all can answer.")

    if args.prewarmup.is_file():
        warm_outcome, warm_reasons, warm_measure = warmup_verdict(
            pd.read_parquet(args.prewarmup), post
        )
        print()
        print("-" * 78)
        print("SECOND PRE-REGISTERED QUESTION: does the gate WARMUP pay, on top of the")
        print("reparameterisation? (pregate -> prewarmup bought 0.0672 mae on caco2_wang;")
        print("prewarmup -> warmup is the separate, smaller increment.)")
        print()
        for name, e in sorted(warm_measure["effects"].items()):
            print(
                f"{name:28s} raw {e['raw_gain']:+8.4f}  pooled sd {e['pooled_sd']:.4f}  "
                f"effect {e['effect']:+6.2f} sd"
            )
        print()
        print(f"VERDICT: {warm_outcome}")
        for reason in warm_reasons:
            print(f"  - {reason}")
    else:
        print()
        print(f"no prewarmup arm at {args.prewarmup}; the warmup question is undecided.")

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
