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

-------------------------------------------------------------------------------------------
THE SECOND CHECK: AN UNSOURCED NUMBER IS INVISIBLE TO THE FIRST ONE

Added 2026-12-27, after this checker passed a quantitative claim that was simply wrong.

The flag on CONFIRM_MIN_GAIN asserted that standardising "runs in the direction that makes a
confirmation easier to reach". Computed afterwards, it does not. The checker above reported
`0 claim(s) marked [unverified]` while that sentence stood, and was right to: the sentence cited
nothing, so there was nothing to verify. **The first check only inspects claims that cite
something. A claim with no citation passes by being invisible to it** -- which inverts the
incentive, because the cheapest way to satisfy the gate is to assert without sourcing.

So: a blockquote block containing a measured-looking number must carry SOME source marker -- a
cited test, a referenced file, a link, or an explicit [unverified]. It cannot check that the
source supports the number; no script can. It makes the unsourced case loud instead of silent.

Scope, stated because it is deliberately crude:

* Only BLOCKQUOTE blocks (`>`), which is where this project puts annotation, retraction and
  flagging -- the reasoning, as opposed to the record. Ordinary prose is not scanned; it is
  usually adjacent to the table it describes, and scanning it produced mostly noise.
* The unit is the BLOCK, not the line. Line granularity flagged 15 places, almost all of them
  continuation lines of a block that cites its source three lines further down. Block
  granularity flagged 2, both real. The checker is useless if its output is ignored.
* "Measured-looking" means a decimal with three or more places. Integers, percentages, dates and
  two-place decimals are not matched. This misses real claims -- "22 of 22" is quantitative and
  passes -- and that is the tuning, not an oversight.
* Table rows inside a blockquote are not scanned for the number, only for the marker: a table IS
  the record, and requiring every row to cite something is how a checker gets switched off.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# A backticked identifier beginning `test_`. Backticks rather than bare parentheses: prose is full
# of parentheses, and a citation should render as code because that is what it is.
CITATION = re.compile(r"`(test_[a-z0-9_]+)`")

# A citation written as a PATH rather than a bare function name: `tests/test_beam_termination.py`.
# CITATION cannot match it -- `/` and `.` are outside its character class -- so until 2026-12-28
# every such citation was silently uncounted. Seven existed across five documents, including two
# written the same day *to cite the tests proving the beam-termination fix*, which is the §7c
# pattern exactly: the rule was broken in the act of enforcing it. A dangling path citation
# returned exit 0 and the unchanged count 53, which looks identical to a clean gate.
#
# These resolve against files on disk, not against the set of test function names, because a path
# names a module and a module defines many tests.
PATH_CITATION = re.compile(r"`(tests/test_[a-z0-9_]+\.py)`")

# Deliberately unverified, so the gap is declared rather than hidden. Counted, never failed on.
# Not matched inside backticks: the documentation of this convention necessarily writes the marker
# out, and a checker that counts its own explanation as a gap teaches readers to ignore the count.
UNVERIFIED = re.compile(r"(?<!`)\[unverified\](?!`)", re.IGNORECASE)

DEFINITION = re.compile(r"^\s*(?:async\s+)?def\s+(test_[a-z0-9_]+)\s*\(", re.MULTILINE)

# A measured-looking number: three or more decimal places. Two-place decimals are mostly prices,
# versions and section numbers; three is where this project's measurements start (0.0206, 0.3497).
MEASUREMENT = re.compile(r"(?<![\w.])\d+\.\d{3,}(?![\w])")

# Anything that points somewhere a reader can check: a cited test, a referenced file, a link.
SOURCE_MARKER = re.compile(
    r"`test_[a-z0-9_]+`|`[^`]+\.(?:py|md|yaml|yml|parquet|csv|json)`|\]\(", re.IGNORECASE
)

# A table row, inside a blockquote or not. Scanned for markers, not for numbers.
TABLE_ROW = re.compile(r"^\s*>?\s*\|")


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


def path_citations(docs: Path) -> dict[str, list[tuple[Path, int]]]:
    """Cited test FILE path -> every (file, line) citing it."""
    cited: dict[str, list[tuple[Path, int]]] = {}
    for path in sorted(docs.rglob("*.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for name in PATH_CITATION.findall(line):
                cited.setdefault(name, []).append((path, number))
    return cited


def missing_paths(docs: Path, tests: Path) -> dict[str, list[tuple[Path, int]]]:
    """Path-form citations whose file does not exist, keyed by the cited path."""
    root = tests.parent
    return {
        name: places for name, places in path_citations(docs).items() if not (root / name).is_file()
    }


def unverified_markers(docs: Path) -> list[tuple[Path, int]]:
    markers: list[tuple[Path, int]] = []
    for path in sorted(docs.rglob("*.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if UNVERIFIED.search(line):
                markers.append((path, number))
    return markers


def quote_blocks(lines: list[str]) -> list[tuple[int, list[str]]]:
    """Contiguous runs of blockquote lines, as (first line number, lines)."""
    found: list[tuple[int, list[str]]] = []
    current: list[str] = []
    start = 0
    for number, line in enumerate(lines, start=1):
        if line.lstrip().startswith(">"):
            if not current:
                start = number
            current.append(line)
        elif current:
            found.append((start, current))
            current = []
    if current:
        found.append((start, current))
    return found


def unsourced_numbers(docs: Path) -> list[tuple[Path, int, str]]:
    """Blockquote blocks asserting a measured number with nothing to check it against."""
    flagged: list[tuple[Path, int, str]] = []
    for path in sorted(docs.rglob("*.md")):
        for start, body in quote_blocks(path.read_text(encoding="utf-8").splitlines()):
            whole = "\n".join(body)
            prose = "\n".join(line for line in body if not TABLE_ROW.match(line))
            if not MEASUREMENT.search(prose):
                continue
            if SOURCE_MARKER.search(whole) or UNVERIFIED.search(whole):
                continue
            excerpt = next(
                (line.strip(" >") for line in body if MEASUREMENT.search(line)),
                body[0].strip(" >"),
            )
            flagged.append((path, start, excerpt[:96]))
    return flagged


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
    dangling_paths = missing_paths(args.docs, args.tests)

    if args.report:
        places = sum(len(v) for v in cited.values())
        print(f"{len(cited)} test(s) cited in {places} place(s) across {args.docs}")
        by_path = path_citations(args.docs)
        print(
            f"{len(by_path)} test file(s) cited by path in {sum(len(v) for v in by_path.values())} place(s)"
        )
        pending = unverified_markers(args.docs)
        print(f"{len(pending)} claim(s) marked [unverified]")
        for path, number in pending:
            print(f"  {path}:{number}")

    unsourced = unsourced_numbers(args.docs)
    if args.report:
        print(f"{len(unsourced)} reasoning block(s) asserting a number with no source")
        for path, number, excerpt in unsourced:
            print(f"  {path}:{number}  {excerpt}")

    if unsourced:
        print(
            f"\n{len(unsourced)} reasoning block(s) assert a measured number and cite nothing:",
            file=sys.stderr,
        )
        for path, number, excerpt in unsourced:
            print(f"  {path}:{number}  {excerpt}", file=sys.stderr)
        print(
            "\nThe first check only inspects claims that cite something, so an unsourced number "
            "passes by being invisible to it. Cite the test, the script or the record that "
            "produced the number, or mark the block [unverified] and say why.",
            file=sys.stderr,
        )
        return 1

    if dangling_paths:
        print(f"\n{len(dangling_paths)} cited test file(s) do not exist:", file=sys.stderr)
        for name in sorted(dangling_paths):
            for path, number in dangling_paths[name]:
                print(f"  {path}:{number} cites `{name}`", file=sys.stderr)
        print(
            "\nA citation written as a path is checked against the file on disk. Until "
            "2026-12-28 this form was not checked at all, so such a claim passed by being "
            "invisible -- prefer naming the test function, which pins the specific claim.",
            file=sys.stderr,
        )
        return 1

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
