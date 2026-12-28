"""Can the `feasible` verdict be reached at all with the configured catalogue?

    python -I scripts/catalogue_ceiling.py --check-only

Exit 0 if the ground truth itself clears the bar often enough to make `feasible` meaningful,
3 if the bucket is effectively unreachable, 2 on an input error.

WHY THIS EXISTS. `feasible` requires EVERY fragment of a candidate to be in the building-block
catalogue. That is a property of the catalogue as much as of the model, so a near-zero `feasible`
rate has two possible causes and they call for opposite responses:

  - the model proposes routes from material nobody stocks  -> a model result;
  - the catalogue does not contain the kind of molecule any correct answer would name
    -> a configuration result, and the bucket is unreachable whatever the model does.

Telling them apart needs no model. Score the RECORDED reactants -- the known-correct answer -- and
see whether they would be called `feasible`. If the ground truth fails, the ceiling is the
catalogue's and no model can raise it.

Measured 2026-12-28 against `data/zinc/corpus.parquet`: 6 of 3,415 true reactant fragments (0.2%)
are in the catalogue and 0 of 2,000 true reactant SETS are wholly in it. A perfect prediction is
bucketed `one_step_short` in 2,000 of 2,000 cases, so the 9 `feasible` verdicts out of 4,907 are
not a measurement of purchasability.

The cause is that the stand-in is a SCREENING library -- drug-like molecules you would assay --
where a reagent catalogue holds the simple material you build from: Boc anhydride, aryl halides,
amines. `building_blocks.from_zinc_corpus` says so on load. This script makes the consequence a
number rather than a caveat.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from admet.feasibility.building_blocks import from_zinc_corpus

#: Below this fraction of ground-truth reactant sets being wholly catalogued, the `feasible`
#: bucket cannot carry the meaning §6 of 13-FEASIBILITY gives it.
MEANINGFUL_GROUND_TRUTH_RATE = 0.05
UNREACHABLE = 3


def measure(catalogue_path: Path, reactions: Path, *, split: str, limit: int) -> dict[str, object]:
    catalogue = from_zinc_corpus(str(catalogue_path))
    frame = pd.read_parquet(reactions)
    rows = frame.loc[frame["split"] == split, "reactants"]
    if limit > 0:
        rows = rows.head(limit)
    if rows.empty:
        raise ValueError(f"no rows in split {split!r} of {reactions}")

    fragments = catalogued = whole = 0
    for record in rows:
        parts = str(record).split(".")
        present = sum(1 for part in parts if part in catalogue)
        fragments += len(parts)
        catalogued += present
        whole += int(present == len(parts))

    return {
        "catalogue": str(catalogue_path),
        "catalogue_size": len(catalogue),
        "reactions": str(reactions),
        "split": split,
        "n_reactions": len(rows),
        "n_fragments": fragments,
        "fragments_catalogued": catalogued,
        "fragment_rate": catalogued / fragments,
        "sets_wholly_catalogued": whole,
        "ground_truth_feasible_rate": whole / len(rows),
    }


def reachable(report: dict[str, object]) -> bool:
    return float(report["ground_truth_feasible_rate"]) >= MEANINGFUL_GROUND_TRUTH_RATE


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", type=Path, default=Path("../data/zinc/corpus.parquet"))
    parser.add_argument("--reactions", type=Path, default=Path("../data/uspto/reactions.parquet"))
    parser.add_argument("--split", default="test")
    parser.add_argument("--limit", type=int, default=2000, help="0 for the whole split.")
    parser.add_argument("--out", type=Path, default=Path("results/catalogue_ceiling.json"))
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args(argv)

    for path in (args.catalogue, args.reactions):
        if not path.is_file():
            print(f"missing input: {path}", file=sys.stderr)
            return 2
    try:
        report = measure(args.catalogue, args.reactions, split=args.split, limit=args.limit)
    except (FileNotFoundError, ValueError, KeyError) as exc:
        print(f"cannot measure: {exc}", file=sys.stderr)
        return 2

    print(f"catalogue: {report['catalogue_size']} molecules")
    print(
        f"true reactant fragments in it: {report['fragments_catalogued']}/{report['n_fragments']}"
        f" ({report['fragment_rate']:.1%})"
    )
    print(
        f"true reactant SETS wholly in it: {report['sets_wholly_catalogued']}"
        f"/{report['n_reactions']} ({report['ground_truth_feasible_rate']:.1%})"
    )
    verdict = "REACHABLE" if reachable(report) else "UNREACHABLE"
    print(f"the `feasible` bucket is {verdict} for a PERFECT prediction")

    if not args.check_only:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {args.out}")

    return 0 if reachable(report) else UNREACHABLE


if __name__ == "__main__":
    raise SystemExit(main())
