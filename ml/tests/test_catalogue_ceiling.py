"""The `feasible` bucket's ceiling is the catalogue's, and that is measurable without a model.

A near-zero `feasible` rate has two possible causes that call for opposite responses: the model
proposing unstockable routes, or the catalogue not containing the kind of molecule any correct
answer would name. Scoring the RECORDED reactants separates them -- if the known-correct answer is
not `feasible`, no model can make the bucket reachable.

Measured against the project's stand-in catalogue on 2026-12-28: 0 of 2,000 true reactant sets are
wholly in it, so a perfect prediction is bucketed `one_step_short` 2,000 times out of 2,000.

Per §7c the must-PASS case is tested first: a checker stuck on UNREACHABLE would look identical to
a correct one from outside, and reporting "unreachable" is the conservative-looking answer that
silently withholds a working bucket.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

_SPEC = importlib.util.spec_from_file_location(
    "catalogue_ceiling", Path(__file__).resolve().parent.parent / "scripts" / "catalogue_ceiling.py"
)
assert _SPEC and _SPEC.loader
catalogue_ceiling = importlib.util.module_from_spec(_SPEC)
sys.modules["catalogue_ceiling"] = catalogue_ceiling
_SPEC.loader.exec_module(catalogue_ceiling)


@pytest.fixture
def inputs(tmp_path: Path) -> tuple[Path, Path]:
    """A two-molecule catalogue and reactions whose truth is inside or outside it."""
    catalogue = tmp_path / "catalogue.parquet"
    pd.DataFrame({"smiles": ["CCO", "CCN"], "inchikey": ["A" * 27, "B" * 27]}).to_parquet(catalogue)
    return catalogue, tmp_path / "reactions.parquet"


def _reactions(path: Path, reactants: list[str]) -> Path:
    pd.DataFrame(
        {
            "split": ["test"] * len(reactants),
            "product": ["C"] * len(reactants),
            "reactants": reactants,
        }
    ).to_parquet(path)
    return path


def test_a_catalogue_that_covers_the_truth_is_reachable(inputs: tuple[Path, Path]) -> None:
    """The must-pass case. Every true reactant is in the catalogue, so the bucket is usable."""
    catalogue, reactions = inputs
    _reactions(reactions, ["CCO.CCN", "CCO", "CCN.CCO"])

    assert (
        catalogue_ceiling.main(
            [
                "--catalogue",
                str(catalogue),
                "--reactions",
                str(reactions),
                "--limit",
                "0",
                "--check-only",
            ]
        )
        == 0
    )


def test_a_catalogue_that_misses_the_truth_is_unreachable(inputs: tuple[Path, Path]) -> None:
    """The real configuration's shape: nothing the truth names is stocked."""
    catalogue, reactions = inputs
    _reactions(reactions, ["c1ccccc1Br.NCCO", "CC(C)(C)OC(=O)OC(=O)OC(C)(C)C"])

    assert (
        catalogue_ceiling.main(
            [
                "--catalogue",
                str(catalogue),
                "--reactions",
                str(reactions),
                "--limit",
                "0",
                "--check-only",
            ]
        )
        == catalogue_ceiling.UNREACHABLE
    )


def test_one_missing_fragment_disqualifies_the_whole_set(inputs: tuple[Path, Path]) -> None:
    """`feasible` needs EVERY fragment. A partly-stocked set must not count."""
    catalogue, reactions = inputs
    _reactions(reactions, ["CCO.c1ccccc1Br"] * 4)

    report = catalogue_ceiling.measure(catalogue, reactions, split="test", limit=0)

    assert report["fragments_catalogued"] == 4, "the stocked half should still be counted"
    assert report["sets_wholly_catalogued"] == 0, "a set with one missing fragment is not feasible"
    assert report["ground_truth_feasible_rate"] == 0.0


def test_the_check_reports_rather_than_writes_when_asked(
    inputs: tuple[Path, Path], tmp_path: Path
) -> None:
    """§7a: a gate gets a --check-only mode that decides and writes nothing."""
    catalogue, reactions = inputs
    _reactions(reactions, ["CCO"])
    out = tmp_path / "unwritten.json"

    catalogue_ceiling.main(
        [
            "--catalogue",
            str(catalogue),
            "--reactions",
            str(reactions),
            "--limit",
            "0",
            "--out",
            str(out),
            "--check-only",
        ]
    )

    assert not out.exists(), "--check-only wrote a file"


def test_a_missing_input_is_an_error_not_a_verdict(
    inputs: tuple[Path, Path], tmp_path: Path
) -> None:
    """ "Could not run" and "unreachable" must be different answers to a caller."""
    catalogue, _ = inputs

    code = catalogue_ceiling.main(
        [
            "--catalogue",
            str(catalogue),
            "--reactions",
            str(tmp_path / "absent.parquet"),
            "--check-only",
        ]
    )

    assert code == 2
    assert code != catalogue_ceiling.UNREACHABLE
