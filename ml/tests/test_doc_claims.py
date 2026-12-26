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
