"""Check the reproduced canonical USPTO-50k partition against a published split file.

    D=<some empty dir>
    for f in train valid test; do
      curl -sS -f -L -o "$D/$f.csv" \
        "https://raw.githubusercontent.com/uta-smile/RetroXpert/canonical_product/data/USPTO50K/canonicalized_csv/$f.csv"
    done
    python -I scripts/verify_canonical_split.py --published "$D"

Exit 0 if the reproduction and the published file agree on BOTH counts and membership, 1 if
either differs, 2 on a usage or input error.

**Why this exists, and why counts alone were not enough.** `admet.feasibility.data`
reproduces the canonical partition from retrosim's `get_data.py` rather than downloading it,
because a split file in somebody's repository is an artefact with no provenance -- the same rule
that sent the MiniMol reference values back to the paper. The reproduction was first checked
against the published per-split sizes 40008/5001/5007.

That check was weak in a way worth stating plainly: those three integers entered this repository
from the agent's own prior knowledge, corroborated only by an unattributed third-party mirror,
not from a paper. A reproduction agreeing with a number nobody sourced is the `bioavailability_ma`
failure in miniature. And even with the counts sourced, equal counts are *consistent with*
identical membership without establishing it -- three integers cannot distinguish the canonical
partition from a different partition of the same shape.

So this compares the row sets. Note that a raw `rxn_smiles` diff reports a difference that is
cosmetic: the published branch is named `canonical_product` and rewrites the SMILES, so nearly
every string differs while the reactions are the same. The comparison therefore runs on a
transformation-invariant key -- atom mapping stripped and both sides canonicalised by this
project's own parser, which is the form the model actually trains on.

The published CSVs are read strictly as untrusted input: the directory is an argument, it is
expected to contain nothing else, and this script should be run under `python -I`. The published
file is used for this comparison ONLY. Nothing in the pipeline reads it, and it is deliberately
not committed: it is a check on our reproduction, not a data source.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from rdkit import RDLogger

from admet.feasibility.data import (
    CANONICAL_SPLIT_SIZES,
    assign_canonical_split,
    parse_reaction_smiles,
)

#: Where the published file was fetched from, recorded so the comparison is repeatable.
PUBLISHED_SOURCE = (
    "https://raw.githubusercontent.com/uta-smile/RetroXpert/canonical_product/"
    "data/USPTO50K/canonicalized_csv/{split}.csv"
)

#: The repository above is RetroXpert (arXiv:2011.02893). It is used here as a *distribution* of
#: the partition, not as its definition: the definition is retrosim's `get_data.py`, which GLN
#: (Dai et al., NeurIPS 2019, arXiv:2001.01408) names as the source of its split.
PUBLISHED_PROVENANCE = "uta-smile/RetroXpert@canonical_product (arXiv:2011.02893)"

SPLITS = ("train", "valid", "test")


def canonical_pairs(reactions: pd.Series) -> set[tuple[str, str]]:
    """(product, reactants) with atom mapping stripped and both sides canonicalised."""
    pairs: set[tuple[str, str]] = set()
    for value in reactions.astype(str):
        parsed = parse_reaction_smiles(value)
        if parsed is not None:
            pairs.add(parsed)
    return pairs


def compare(
    raw_csv: Path,
    published_dir: Path,
    *,
    expected_sizes: dict[str, int] | None = None,
) -> dict[str, object]:
    """Reproduce the partition and diff it against the published files, split by split.

    `expected_sizes` is a parameter rather than the constant so a test can drive this over a
    small fixture. A checker whose expectations are literals is a checker no test can reach,
    which is section 7a's lesson and the reason the gate-health bug survived review.
    """
    expected = dict(CANONICAL_SPLIT_SIZES if expected_sizes is None else expected_sizes)
    frame = pd.read_csv(raw_csv)
    frame["dataset"] = assign_canonical_split(frame)

    reproduced_sizes = {name: int(count) for name, count in frame["dataset"].value_counts().items()}
    report: dict[str, object] = {
        "retrieved": datetime.now(UTC).date().isoformat(),
        "published_source": PUBLISHED_SOURCE,
        "published_provenance": PUBLISHED_PROVENANCE,
        "raw_csv": str(raw_csv),
        "reproduced_sizes": reproduced_sizes,
        "expected_sizes": expected,
        "splits": {},
    }

    RDLogger.DisableLog("rdApp.*")
    try:
        for split in SPLITS:
            path = published_dir / f"{split}.csv"
            if not path.is_file():
                raise FileNotFoundError(f"{path} is missing; see this module's docstring.")
            published = pd.read_csv(path)
            if "rxn_smiles" not in published.columns:
                raise ValueError(
                    f"{path} has no rxn_smiles column; columns {list(published.columns)}"
                )

            ours = canonical_pairs(frame.loc[frame["dataset"] == split, "rxn_smiles"])
            theirs = canonical_pairs(published["rxn_smiles"])
            only_ours = ours - theirs
            only_theirs = theirs - ours

            report["splits"][split] = {  # type: ignore[index]
                "published_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "published_rows": len(published),
                "reproduced_rows": int((frame["dataset"] == split).sum()),
                "reproduced_pairs": len(ours),
                "published_pairs": len(theirs),
                "only_reproduced": len(only_ours),
                "only_published": len(only_theirs),
                "membership_identical": not only_ours and not only_theirs,
            }
    finally:
        RDLogger.EnableLog("rdApp.*")

    return report


def verdict(report: dict[str, object]) -> bool:
    """True only if counts match the expectation AND every split's membership is identical."""
    counts_match = report["reproduced_sizes"] == report["expected_sizes"]
    splits: dict[str, dict[str, object]] = report["splits"]  # type: ignore[assignment]
    rows_match = all(
        entry["published_rows"] == entry["reproduced_rows"] for entry in splits.values()
    )
    membership = all(bool(entry["membership_identical"]) for entry in splits.values())
    return bool(counts_match and rows_match and membership)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--raw",
        type=Path,
        default=Path("../data/uspto/raw/uspto50k_retrosim.csv"),
        help="The pinned retrosim data_processed.csv this project already downloads.",
    )
    parser.add_argument(
        "--published",
        type=Path,
        required=True,
        help="A directory of its own holding train.csv, valid.csv and test.csv.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Where to write the comparison record. Omitted, it is only printed.",
    )
    parser.add_argument(
        "--expect-sizes",
        type=str,
        default=None,
        help=(
            'JSON per-split sizes, e.g. \'{"train": 8, "valid": 1, "test": 1}\'. Defaults to the '
            "canonical 40008/5001/5007. Exists so a test can drive this over a small fixture "
            "rather than only over the production corpus."
        ),
    )
    args = parser.parse_args(argv)

    expected_sizes = None
    if args.expect_sizes is not None:
        try:
            expected_sizes = {str(k): int(v) for k, v in json.loads(args.expect_sizes).items()}
        except (ValueError, AttributeError) as exc:
            print(f"--expect-sizes is not valid JSON object of ints: {exc}", file=sys.stderr)
            return 2

    if not args.raw.is_file():
        print(f"missing raw CSV: {args.raw}", file=sys.stderr)
        return 2

    try:
        report = compare(args.raw, args.published, expected_sizes=expected_sizes)
    except (FileNotFoundError, ValueError) as exc:
        # Exit 2, not 1, and never a traceback: "the published files are not there" is a
        # different answer from "they are there and they differ", and a checker that cannot
        # tell them apart is one whose failures nobody can act on. A missing artefact is the
        # result, not a reason to look somewhere else for one.
        print(f"cannot compare: {exc}", file=sys.stderr)
        return 2

    passed = verdict(report)
    report["verdict"] = "IDENTICAL" if passed else "DIFFERS"

    splits: dict[str, dict[str, object]] = report["splits"]  # type: ignore[assignment]
    for split, entry in splits.items():
        print(
            f"{split:6s}: reproduced {entry['reproduced_pairs']}, "
            f"published {entry['published_pairs']}, "
            f"only-ours {entry['only_reproduced']}, only-theirs {entry['only_published']} "
            f"-> {'IDENTICAL' if entry['membership_identical'] else 'DIFFERS'}"
        )
    print(f"counts: reproduced {report['reproduced_sizes']} vs expected {report['expected_sizes']}")
    print(f"VERDICT={report['verdict']}")

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        print(f"comparison recorded -> {args.out}")

    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
