"""Overlap between a pretraining corpus and the benchmark test splits."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from admet.eval.pretraining_overlap import (
    OverlapReport,
    inchikeys,
    overlap_for_dataset,
    skeleton_keys,
    write_report,
)

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
ETHANOL = "CCO"
CAFFEINE = "Cn1cnc2c1c(=O)n(C)c(=O)n2C"


def test_inchikey_is_independent_of_how_the_smiles_is_written() -> None:
    """`OCC` and `CCO` are one molecule. A textual comparison would miss the overlap."""
    assert inchikeys(["OCC"]) == inchikeys(["CCO"])


def test_unparseable_smiles_is_dropped_not_guessed() -> None:
    assert inchikeys(["not_a_molecule", ETHANOL]) == inchikeys([ETHANOL])


def test_overlap_counts_only_shared_structures() -> None:
    report = overlap_for_dataset(
        dataset="toy",
        test_smiles=[ASPIRIN, ETHANOL, CAFFEINE],
        corpus_keys=inchikeys([ASPIRIN, "CCCC"]),
        corpus_name="largemix",
    )
    assert report.n_test == 3
    assert report.n_overlapping == 1
    assert report.fraction == 1 / 3


def test_no_overlap_reports_zero_rather_than_failing() -> None:
    report = overlap_for_dataset(
        dataset="toy",
        test_smiles=[ETHANOL],
        corpus_keys=inchikeys([CAFFEINE]),
        corpus_name="largemix",
    )
    assert report.n_overlapping == 0
    assert report.fraction == 0.0


def test_connectivity_matching_catches_a_stereoisomer_that_exact_matching_misses() -> None:
    """A test compound's enantiomer in the pretraining corpus is exposure the exact key hides."""
    left, right = "C[C@H](N)C(=O)O", "C[C@@H](N)C(=O)O"
    exact = overlap_for_dataset(
        dataset="toy", test_smiles=[left], corpus_keys=inchikeys([right]), corpus_name="c"
    )
    loose = overlap_for_dataset(
        dataset="toy",
        test_smiles=[left],
        corpus_keys=inchikeys([right]),
        corpus_name="c",
        connectivity_only=True,
    )
    assert exact.n_overlapping == 0
    assert loose.n_overlapping == 1


def test_skeleton_key_is_the_first_block() -> None:
    assert skeleton_keys({"BSYNRYMUTXBXSQ-UHFFFAOYSA-N"}) == {"BSYNRYMUTXBXSQ"}


def test_empty_test_split_does_not_divide_by_zero() -> None:
    assert OverlapReport("toy", 0, 0, "c").fraction == 0.0


def test_report_is_written_as_a_committable_csv(tmp_path: Path) -> None:
    path = tmp_path / "overlap.csv"
    write_report([OverlapReport("caco2_wang", 182, 40, "largemix")], path)
    frame = pd.read_csv(path)
    assert frame.n_overlapping.iloc[0] == 40
    assert abs(float(frame.fraction.iloc[0]) - 40 / 182) < 1e-9
