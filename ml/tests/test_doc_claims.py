"""The checker that keeps documentation honest needs to be honest itself.

It is a CI gate, so the failure that matters most is the silent pass: a checker that finds no
citations, or never fails, turns a guarantee into decoration.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "check_doc_claims", Path(__file__).resolve().parents[1] / "scripts" / "check_doc_claims.py"
)
assert _SPEC and _SPEC.loader
check_doc_claims = importlib.util.module_from_spec(_SPEC)
sys.modules["check_doc_claims"] = check_doc_claims
_SPEC.loader.exec_module(check_doc_claims)


@pytest.fixture
def tree(tmp_path: Path) -> tuple[Path, Path]:
    docs = tmp_path / "docs"
    tests = tmp_path / "tests"
    docs.mkdir()
    tests.mkdir()
    (tests / "test_real.py").write_text(
        "def test_one_that_exists() -> None:\n    pass\n\n"
        "async def test_an_async_one() -> None:\n    pass\n",
        encoding="utf-8",
    )
    return docs, tests


def test_a_citation_that_resolves_passes(tree: tuple[Path, Path]) -> None:
    docs, tests = tree
    (docs / "a.md").write_text("The loop halts (`test_one_that_exists`).", encoding="utf-8")
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 0


def test_a_citation_that_does_not_resolve_fails(tree: tuple[Path, Path]) -> None:
    """The whole point. A renamed or deleted test must break the build."""
    docs, tests = tree
    (docs / "a.md").write_text("The loop halts (`test_renamed_away`).", encoding="utf-8")
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 1


def test_an_async_test_counts_as_defined(tree: tuple[Path, Path]) -> None:
    docs, tests = tree
    (docs / "a.md").write_text("Served (`test_an_async_one`).", encoding="utf-8")
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 0


def test_the_failure_names_the_file_and_line(tree: tuple[Path, Path], capsys: Any) -> None:
    """A checker that fails without saying where is a checker people disable."""
    docs, tests = tree
    (docs / "a.md").write_text("one\ntwo\nthree (`test_missing_here`)\n", encoding="utf-8")
    check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)])
    captured = capsys.readouterr()
    assert "a.md:3" in captured.err
    assert "test_missing_here" in captured.err


def test_a_bare_test_name_outside_backticks_is_not_a_citation(tree: tuple[Path, Path]) -> None:
    """Prose is full of parentheses; a citation renders as code because that is what it is."""
    docs, tests = tree
    (docs / "a.md").write_text("We should add test_not_written_yet one day.", encoding="utf-8")
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 0
    assert check_doc_claims.citations(docs) == {}


def test_the_unverified_marker_is_counted_but_never_fails(tree: tuple[Path, Path]) -> None:
    docs, tests = tree
    (docs / "a.md").write_text("The loader halts on contamination. [unverified]", encoding="utf-8")
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 0
    assert len(check_doc_claims.unverified_markers(docs)) == 1


def test_a_backticked_marker_is_not_counted(tree: tuple[Path, Path]) -> None:
    """The documentation of this convention writes the marker out; counting its own explanation
    as a gap teaches readers to ignore the count."""
    docs, _ = tree
    (docs / "a.md").write_text("Mark it `[unverified]` and say so.", encoding="utf-8")
    assert check_doc_claims.unverified_markers(docs) == []


def test_a_missing_tree_is_an_error_not_a_pass(tree: tuple[Path, Path]) -> None:
    """Exit 2, not 0. A typo'd path that silently passed would disable the gate repo-wide."""
    docs, tests = tree
    assert check_doc_claims.main(["--docs", str(docs / "nope"), "--tests", str(tests)]) == 2
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests / "nope")]) == 2


def test_the_real_documentation_tree_passes() -> None:
    """The repository's own docs, as a regression -- this is what CI runs."""
    root = Path(__file__).resolve().parents[2]
    cited, missing = check_doc_claims.check(root / "docs", root / "ml" / "tests")
    assert not missing, f"orphaned citations: {sorted(missing)}"
    assert len(cited) > 10, "the convention is not actually in use; retrofit was not applied"


# ── the second check: an unsourced number is invisible to the first one ─────────
# Added 2026-12-27. The first check only inspects claims that CITE something, so a quantitative
# assertion with no citation passes by being invisible to it -- which is how a claim about the
# standardised correction's direction got through while the checker reported 0 unverified.
def test_an_unsourced_number_in_a_reasoning_block_fails(tree: tuple[Path, Path]) -> None:
    """THE REGRESSION. This exact shape passed the old checker with a clean report."""
    docs, tests = tree
    (docs / "a.md").write_text(
        "> The correction runs in the direction that makes a confirmation easier to reach,\n"
        "> since the mean margin of 0.0671 sits above the threshold.\n",
        encoding="utf-8",
    )
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 1


def test_citing_a_test_anywhere_in_the_block_sources_it(tree: tuple[Path, Path]) -> None:
    """The unit is the BLOCK, not the line. Line granularity flagged 15 places in the real docs,
    almost all continuation lines of a block that cites its source further down; block
    granularity flagged 2, both real. A checker whose output gets ignored is not a checker."""
    docs, tests = tree
    (docs / "a.md").write_text(
        "> The mean margin is 0.0671 across the six endpoints, which is not a quantity\n"
        "> because they are scored on three scales.\n"
        ">\n"
        "> Proven by `test_one_that_exists`.\n",
        encoding="utf-8",
    )
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 0


def test_naming_the_record_the_number_came_from_sources_it(tree: tuple[Path, Path]) -> None:
    """A results file is a legitimate source: it is what a reader would open to check."""
    docs, tests = tree
    (docs / "a.md").write_text(
        "> The gate work bought 0.0672 on this endpoint.\n"
        ">\n"
        "> Source: `results/ablation_gnn_lstm_pregate.parquet`, 5 seeds.\n",
        encoding="utf-8",
    )
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 0


def test_an_explicit_unverified_marker_is_an_accepted_escape(tree: tuple[Path, Path]) -> None:
    """Declaring the gap is the existing convention and must stay cheaper than hiding it."""
    docs, tests = tree
    (docs / "a.md").write_text(
        "> Roughly 0.0376 is expected here. [unverified] -- not yet recomputed from the record.\n",
        encoding="utf-8",
    )
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 0


def test_a_table_row_inside_a_block_is_not_itself_an_assertion(tree: tuple[Path, Path]) -> None:
    """A table IS the record. Requiring every row to cite something is how a gate gets switched
    off, so rows are scanned for markers and not for numbers."""
    docs, tests = tree
    (docs / "a.md").write_text(
        "> | endpoint | sd |\n> |---|---:|\n> | `ames` | 0.0253 |\n> | `bbb_martins` | 0.0244 |\n",
        encoding="utf-8",
    )
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 0


def test_ordinary_prose_is_out_of_scope_and_that_is_the_tuning(tree: tuple[Path, Path]) -> None:
    """Deliberately crude. Scanning prose produced mostly noise because prose sits next to the
    table it describes; blockquotes are where this project puts annotation and flagging. The
    limit is recorded as a limit rather than presented as coverage."""
    docs, tests = tree
    (docs / "a.md").write_text("The mean margin is 0.0671 across the six endpoints.\n")
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 0


def test_a_two_place_decimal_is_not_treated_as_a_measurement(tree: tuple[Path, Path]) -> None:
    """Versions, section numbers and percentages are two places; this project's measurements
    start at three. Another declared limit of the tuning."""
    docs, tests = tree
    (docs / "a.md").write_text("> Version 2.15 of torch, and roughly 0.50 is chance.\n")
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 0


def test_the_real_documentation_tree_has_no_unsourced_numbers(tree: tuple[Path, Path]) -> None:
    """Drives the check over the committed docs, which is what CI does. Skipped if absent."""
    docs = Path(__file__).resolve().parents[2] / "docs"
    if not docs.is_dir():
        pytest.skip("documentation tree not present")
    assert check_doc_claims.unsourced_numbers(docs) == []


# --------------------------------------------------------------------------------------------
# Path-form citations. Added 2026-12-28, after the gate was found blind to them.
#
# `CITATION` matches a bare backticked function name, so a citation written as a PATH --
# `tests/test_beam_termination.py` -- matched nothing and was never checked. Seven such citations
# existed across five documents. Two of them had been written that same day to cite the tests
# proving the beam-termination fix, so the claim "pinned by test" was itself unpinned. A
# deliberately dangling path citation returned exit 0 and the unchanged count "all 53 cited
# test(s) exist", which is indistinguishable from a clean gate.
#
# Per §7c the must-PASS case comes first: a checker stuck on FAIL looks identical to a correct one
# from outside, and no number of must-fail tests would reveal it.
# --------------------------------------------------------------------------------------------


def test_a_path_citation_whose_file_exists_passes(tree: tuple[Path, Path]) -> None:
    """The must-pass case. `test_real.py` is in the fixture tree, so this must be clean."""
    docs, tests = tree
    (docs / "a.md").write_text("Proved by `tests/test_real.py`.", encoding="utf-8")
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 0


def test_a_path_citation_whose_file_is_absent_fails(tree: tuple[Path, Path]) -> None:
    """The regression proper: this returned 0 before 2026-12-28."""
    docs, tests = tree
    (docs / "a.md").write_text("Proved by `tests/test_absent.py`.", encoding="utf-8")
    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 1


def test_the_path_failure_names_the_file_and_line(tree: tuple[Path, Path], capsys: Any) -> None:
    """A gate that fails without saying where is a gate people disable."""
    docs, tests = tree
    (docs / "a.md").write_text("line one\nProved by `tests/test_absent.py`.", encoding="utf-8")

    check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)])

    captured = capsys.readouterr().err
    assert "a.md:2" in captured
    assert "tests/test_absent.py" in captured


def test_a_path_citation_is_counted_in_the_report(tree: tuple[Path, Path], capsys: Any) -> None:
    """The count is the evidence the citation was seen at all.

    The blind spot presented as a count that did not move when citations were added -- so the
    count being wired to the path form is the thing that makes the gap visible next time.
    """
    docs, tests = tree
    (docs / "a.md").write_text("Proved by `tests/test_real.py`.", encoding="utf-8")

    check_doc_claims.main(["--docs", str(docs), "--tests", str(tests), "--report"])

    assert "1 test file(s) cited by path" in capsys.readouterr().out


def test_an_empty_documentation_tree_is_not_quietly_a_pass(tree: tuple[Path, Path]) -> None:
    """§7c: a test for a gate must fail when pointed at an empty tree, or it is reading production.

    Here the tree is real but the *citation* is absent from it, which is the same trap one level
    down: the fixture's `tests/` holds `test_real.py` and nothing else, so a path citation naming
    anything in the repository's own `ml/tests/` must still fail. If this passes, `missing_paths`
    is resolving against the real checkout rather than the tree it was handed.
    """
    docs, tests = tree
    (docs / "a.md").write_text("Proved by `tests/test_doc_claims.py`.", encoding="utf-8")

    assert check_doc_claims.main(["--docs", str(docs), "--tests", str(tests)]) == 1
