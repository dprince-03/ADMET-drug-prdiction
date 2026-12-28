"""An exit status proves a process ended, not that it wrote anything.

These pin the behaviour added on 2026-12-26, after `results/figures/published_gap.png` was found
never to have rendered: the drawing code raised, the call site printed one `skipped:` line, and
the command exited 0 for weeks.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from admet.training.artefacts import (
    MissingArtefactError,
    check_artefacts,
    existing,
    warn_on_missing,
)


def test_all_present_passes(tmp_path: Path) -> None:
    path = tmp_path / "figure.png"
    path.write_bytes(b"not really a png, but not empty either")
    check_artefacts({"the figure": path}, context="a run")


def test_a_missing_file_raises_and_names_it(tmp_path: Path) -> None:
    with pytest.raises(MissingArtefactError) as caught:
        check_artefacts({"the loss curve": tmp_path / "absent.png"}, context="ames seed 0")
    message = str(caught.value)
    assert "ames seed 0" in message, "the error must say which run failed"
    assert "the loss curve" in message, "the error must say which artefact is missing"
    assert "absent.png" in message


def test_an_empty_file_counts_as_missing(tmp_path: Path) -> None:
    """matplotlib creates the file before writing it, so an interrupted write looks like success."""
    path = tmp_path / "truncated.png"
    path.touch()
    with pytest.raises(MissingArtefactError, match="exists but is empty"):
        check_artefacts({"the grid": path}, context="a run")


def test_every_missing_artefact_is_reported_at_once(tmp_path: Path) -> None:
    """Fixing one at a time, with a full run between each, is how this goes unnoticed."""
    present = tmp_path / "there.csv"
    present.write_text("a,b\n1,2\n")
    with pytest.raises(MissingArtefactError) as caught:
        check_artefacts(
            {
                "the first": tmp_path / "one.png",
                "the second": tmp_path / "two.png",
                "the third": present,
            },
            context="a sweep",
        )
    message = str(caught.value)
    assert "the first" in message
    assert "the second" in message
    assert "the third" not in message, "a present artefact must not be reported as missing"


def test_warn_on_missing_does_not_raise_but_returns_the_problems(tmp_path: Path) -> None:
    problems = warn_on_missing({"the figure": tmp_path / "nope.png"}, context="a sweep")
    assert len(problems) == 1
    assert "nope.png" in problems[0]


def test_warn_on_missing_returns_nothing_when_all_present(tmp_path: Path) -> None:
    path = tmp_path / "ok.png"
    path.write_bytes(b"bytes")
    assert warn_on_missing({"the figure": path}, context="a sweep") == []


def test_existing_filters_out_absent_and_empty(tmp_path: Path) -> None:
    good = tmp_path / "good.png"
    good.write_bytes(b"bytes")
    empty = tmp_path / "empty.png"
    empty.touch()
    assert existing([good, empty, tmp_path / "absent.png"]) == [good]
