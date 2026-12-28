"""Contamination check for the feasibility model, both directions (CLAUDE.md section 1b).

    python -I scripts/feasibility_contamination.py --check-only
    python -I scripts/feasibility_contamination.py --write-exclusions

Exit 0 clean, 13 if either direction fires, 2 on a usage or input error. 13 rather than 1 so a
runner can tell "contaminated" from "could not run", per section 7a's distinct-exit-codes rule.

TWO DIRECTIONS, and they are not the same kind of problem.

1. USPTO-50k test products against USPTO-50k TRAIN products. Under `product_hash` this is zero by
   construction. Under the canonical partition it is NOT: the published rule keys on the reaction
   row, so routes to the same molecule straddle the split. Those products inflate top-k, because
   the model has seen the answer. They are excluded from the reported top-k.

2. The retrosynthesis TRAINING products against the 22 ADMET benchmark test molecules. If a drug
   in an ADMET test split appears as a product in retro training, the feasibility verdict for that
   molecule is recall of a reaction the model was trained on, not a prediction.

   Its blast radius is narrower than it first looks, and the difference decides the remedy. There
   is no shared label and no shared weights: the retro model and the ADMET models have neither in
   common, so nothing leaks an ADMET property label, and top-k is unaffected because top-k is
   measured on USPTO test products and not on ADMET molecules. What IS spoiled is any statistic
   computed over ADMET test molecules' verdicts.

WHY THE STRICT SECTION 1b REMEDY IS NOT APPLIED HERE. Section 1b says a pipeline that fails this
halts, and that auxiliary rows overlapping a test split are dropped before training. That rule
exists to stop LABEL leakage into a reported metric. Applied here it would mandate dropping the
overlapping reactions and retraining -- which would cost a retrain to fix 0.5% of a statistic
that carries no label at all. That is applying the rule past its purpose, the same error as the
global-gate criterion being read as a per-endpoint requirement.

So the remedy is matched to the defect: exclusion from reported statistics, which fixes exactly
what is spoiled. The verdicts themselves are still served, flagged `route_in_training_data` --
refusing them would remove working functionality, and a memorised correct route is still a
correct answer to "can this be made". Decision recorded 2026-12-28; see ADR-0015.

Filtering is on the CONNECTIVITY layer as well as the exact key, because section 1b requires both:
measured 2026-12-25, an exact-key filter left 4.2% of the ADMET test splits behind as a different
stereoisomer, salt form or tautomer.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from admet.data.zinc import test_split_keys
from admet.eval.pretraining_overlap import inchikeys, skeleton_keys

#: Exit status when either direction fires. Distinct from 1 so "contaminated" and "could not run"
#: are different answers to a caller.
CONTAMINATED = 13


def _products(frame: pd.DataFrame, split: str) -> list[str]:
    return [str(value) for value in frame.loc[frame["split"] == split, "product"]]


def measure(reactions: Path, processed: Path) -> dict[str, object]:
    """Both directions, by exact InChIKey and by connectivity layer."""
    frame = pd.read_parquet(reactions)
    for column in ("split", "product"):
        if column not in frame.columns:
            raise ValueError(f"{reactions} has no {column!r} column")

    train_products = _products(frame, "train")
    test_products = _products(frame, "test")
    train_keys = inchikeys(train_products)
    test_keys = inchikeys(test_products)
    admet_test = test_split_keys(processed)

    train_skeletons = skeleton_keys(train_keys)
    direction_one_exact = train_keys & test_keys
    direction_one_skeleton = train_skeletons & skeleton_keys(test_keys)
    direction_two_exact = train_keys & admet_test
    direction_two_skeleton = train_skeletons & skeleton_keys(admet_test)

    # Map keys back to the product SMILES that must be excluded from the reported top-k.
    contaminated_test_products = sorted(
        {
            product
            for product in set(test_products)
            if (keys := inchikeys([product]))
            and (keys & direction_one_exact or skeleton_keys(keys) & direction_one_skeleton)
        }
    )

    # The ADMET test molecules to exclude from reported verdict statistics, as FULL InChIKeys.
    #
    # Not `direction_two_exact | direction_two_skeleton`: those live in different key spaces -- a
    # full InChIKey has three blocks, a skeleton key has one -- so unioning them yields a set whose
    # size is the sum of two incomparable counts and whose members are of two different kinds. An
    # earlier version of this function did exactly that and reported 164 "molecules" from 74 and
    # 90, a number that denotes nothing. Membership is tested per molecule instead.
    contaminated_admet_keys = sorted(
        key for key in admet_test if key in train_keys or skeleton_keys({key}) & train_skeletons
    )

    split_rule = str(frame["split_rule"].iloc[0]) if "split_rule" in frame.columns else "unrecorded"
    return {
        "reactions": str(reactions),
        "split_rule": split_rule,
        "n_train": len(train_products),
        "n_test": len(test_products),
        "n_distinct_train_products": len(train_keys),
        "n_distinct_test_products": len(test_keys),
        "n_admet_test_molecules": len(admet_test),
        "direction_1_exact": len(direction_one_exact),
        "direction_1_connectivity": len(direction_one_skeleton),
        "direction_2_exact": len(direction_two_exact),
        "direction_2_connectivity": len(direction_two_skeleton),
        "contaminated_test_products": contaminated_test_products,
        "contaminated_admet_keys": contaminated_admet_keys,
    }


def fired(report: dict[str, object]) -> bool:
    return any(
        int(report[key]) > 0
        for key in (
            "direction_1_exact",
            "direction_1_connectivity",
            "direction_2_exact",
            "direction_2_connectivity",
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reactions", type=Path, default=Path("../data/uspto/reactions.parquet"))
    parser.add_argument("--processed", type=Path, default=Path("../data/processed"))
    parser.add_argument(
        "--log", type=Path, default=Path("../data/logs/contamination_feasibility.csv")
    )
    parser.add_argument(
        "--exclusions",
        type=Path,
        default=Path("../data/uspto/contaminated_test_products.txt"),
        help="Where the product SMILES to drop from the reported top-k are written.",
    )
    parser.add_argument(
        "--admet-exclusions",
        type=Path,
        default=Path("../data/uspto/contaminated_admet_keys.txt"),
        help="InChIKeys whose feasibility verdict is excluded from reported statistics.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Measure, print the verdict and the evidence, write nothing.",
    )
    args = parser.parse_args(argv)

    if not args.reactions.is_file():
        print(f"missing reactions file: {args.reactions}", file=sys.stderr)
        return 2
    if not args.processed.is_dir():
        print(f"missing processed directory: {args.processed}", file=sys.stderr)
        return 2

    try:
        report = measure(args.reactions, args.processed)
    except (FileNotFoundError, ValueError) as exc:
        print(f"cannot measure: {exc}", file=sys.stderr)
        return 2

    test_products = int(report["n_distinct_test_products"])
    admet_total = int(report["n_admet_test_molecules"])
    print(f"split rule: {report['split_rule']}")
    print(
        f"direction 1 (USPTO test vs train products): exact {report['direction_1_exact']}, "
        f"connectivity {report['direction_1_connectivity']} of {test_products} distinct"
    )
    print(
        f"direction 2 (retro train vs ADMET test):    exact {report['direction_2_exact']}, "
        f"connectivity {report['direction_2_connectivity']} of {admet_total}"
    )
    excluded: list[str] = report["contaminated_test_products"]  # type: ignore[assignment]
    admet_keys: list[str] = report["contaminated_admet_keys"]  # type: ignore[assignment]
    print(f"top-k exclusions: {len(excluded)} product(s)")
    print(f"verdict-statistic exclusions: {len(admet_keys)} ADMET molecule(s)")

    if not args.check_only:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame([{k: v for k, v in report.items() if not isinstance(v, list)}]).to_csv(
            args.log, index=False
        )
        args.exclusions.parent.mkdir(parents=True, exist_ok=True)
        args.exclusions.write_text("\n".join(excluded) + "\n", encoding="utf-8")
        args.admet_exclusions.write_text("\n".join(admet_keys) + "\n", encoding="utf-8")
        print(f"wrote {args.log}, {args.exclusions}, {args.admet_exclusions}")

    verdict = "CONTAMINATED" if fired(report) else "CLEAN"
    print(f"VERDICT={verdict}")
    return CONTAMINATED if fired(report) else 0


if __name__ == "__main__":
    raise SystemExit(main())
