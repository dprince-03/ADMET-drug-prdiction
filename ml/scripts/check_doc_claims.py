#!/usr/bin/env python3
"""Every behavioural claim in a document cites the test that proves it.

Three documents in two days asserted behaviour the code did not have:

* `23-MODEL-RESULTS` said the gate heatmap read the per-endpoint gate. `plots.py` had never been
  changed; its column selection would have plotted six distribution statistics per branch as six
  extra branches.
* `04-DATA` said the cross-validated refit trained on all of `train_val`. It trains on the
  seed-level train split.
* `05-MODELS` documented `Linear(704 -> 4) -> sigmoid` and gate values "averaged per endpoint",
  after both had been replaced.

Each was found by accident, and each was true when written. Reviewing prose against code catches
them only when someone happens to look. So the convention is now mechanical: a sentence asserting
what the code does names its test, in backticks, and this script fails if that name does not
exist. It cannot check that a test proves what the sentence claims -- no script can -- but it does
guarantee that the cited test exists and still runs, which is what rots when code moves on.

A claim with no test name is then VISIBLY unverified rather than silently wrong, which is the
point: `--report` prints the counts so the ratio is legible.

    python scripts/check_doc_claims.py                     # from ml/
    python scripts/check_doc_claims.py --docs ../docs --tests tests --report
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# A backticked identifier beginning `test_`. Backticks rather than bare parentheses: prose is full
# of parentheses, and a citation should render as code because that is what it is.
CITATION = re.compile(r"`(test_[a-z0-9_]+)`")

# Deliberately unverified, so the gap is declared rather than hidden. Counted, never failed on.
# Not matched inside backticks: the documentation of this convention necessarily writes the marker
# out, and a checker that counts its own explanation as a gap teaches readers to ignore the count.
UNVERIFIED = re.compile(r"(?<!`)\[unverified\](?!`)", re.IGNORECASE)

DEFINITION = re.compile(r"^\s*(?:async\s+)?def\s+(test_[a-z0-9_]+)\s*\(", re.MULTILINE)


def test_names(tests: Path) -> set[str]:
    """Every test function defined under this tree."""
    found: set[str] = set()
    for path in sorted(tests.rglob("test_*.py")):
        found.update(DEFINITION.findall(path.read_text(encoding="utf-8")))
    return found


def citations(docs: Path) -> dict[str, list[tuple[Path, int]]]:
    """Cited test name -> every (file, line) citing it."""
    cited: dict[str, list[tuple[Path, int]]] = {}
    for path in sorted(docs.rglob("*.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for name in CITATION.findall(line):
                cited.setdefault(name, []).append((path, number))
    return cited


def unverified_markers(docs: Path) -> list[tuple[Path, int]]:
    markers: list[tuple[Path, int]] = []
    for path in sorted(docs.rglob("*.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if UNVERIFIED.search(line):
                markers.append((path, number))
    return markers


def check(docs: Path, tests: Path) -> tuple[dict[str, list[tuple[Path, int]]], set[str]]:
    """Returns the citations and the subset of cited names that do not exist."""
    cited = citations(docs)
    known = test_names(tests)
    return cited, {name for name in cited if name not in known}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=Path, default=Path("../docs"))
    parser.add_argument("--tests", type=Path, default=Path("tests"))
    parser.add_argument("--report", action="store_true", help="Print the counts as well.")
    args = parser.parse_args(argv)

    if not args.docs.is_dir():
        print(f"no such documentation tree: {args.docs}", file=sys.stderr)
        return 2
    if not args.tests.is_dir():
        print(f"no such test tree: {args.tests}", file=sys.stderr)
        return 2

    cited, missing = check(args.docs, args.tests)

    if args.report:
        places = sum(len(v) for v in cited.values())
        print(f"{len(cited)} test(s) cited in {places} place(s) across {args.docs}")
        pending = unverified_markers(args.docs)
        print(f"{len(pending)} claim(s) marked [unverified]")
        for path, number in pending:
            print(f"  {path}:{number}")

    if missing:
        print(f"\n{len(missing)} cited test(s) do not exist:", file=sys.stderr)
        for name in sorted(missing):
            for path, number in cited[name]:
                print(f"  {path}:{number} cites `{name}`", file=sys.stderr)
        print(
            "\nEither the test was renamed or removed and the claim is now unproven, or the "
            "citation is a typo. Fix the name, or mark the claim [unverified] and say so.",
            file=sys.stderr,
        )
        return 1

    if cited and not args.report:
        print(f"all {len(cited)} cited test(s) exist")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
