"""The canonical USPTO-50k partition: that it is reproduced, and that the checker can fail.

Two things are under test here and they are different. The first is
`assign_canonical_split`, which reproduces retrosim's `get_data.py` rule. The second is
`scripts/verify_canonical_split.py`, the checker that compares that reproduction against a
published split file -- and per CLAUDE.md section 7c a checker gets a test for the case it must
PASS, because a checker stuck on FAIL and a working one look identical from outside.

The empty-tree test is the one that matters most: if it passes while pointed at a directory with
no published files, the checker is reading production.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from admet.feasibility.data import (
    CANONICAL_SPLIT_SIZES,
    SPLIT_RULES,
    assign_canonical_split,
)

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_canonical_split.py"

#: Ten valid esterifications, written `reactants>>product` as the raw file does. Real SMILES,
#: because the checker canonicalises with RDKit and would silently drop anything unparseable.
_REACTIONS = [
    "CCO.CC(=O)O>>CCOC(C)=O",
    "CCCO.CC(=O)O>>CCCOC(C)=O",
    "CCCCO.CC(=O)O>>CCCCOC(C)=O",
    "CCCCCO.CC(=O)O>>CCCCCOC(C)=O",
    "CCCCCCO.CC(=O)O>>CCCCCCOC(C)=O",
    "CCCCCCCO.CC(=O)O>>CCCCCCCOC(C)=O",
    "CCCCCCCCO.CC(=O)O>>CCCCCCCCOC(C)=O",
    "CCCCCCCCCO.CC(=O)O>>CCCCCCCCCOC(C)=O",
    "CCCCCCCCCCO.CC(=O)O>>CCCCCCCCCCOC(C)=O",
    "CCCCCCCCCCCO.CC(=O)O>>CCCCCCCCCCCOC(C)=O",
]

#: 10 rows of one class: int(0.8*10)=8 train, int(0.9*10)=9 so 1 valid, remainder 1 test.
_FIXTURE_SIZES = {"train": 8, "valid": 1, "test": 1}


def _raw_csv(directory: Path, reactions: list[str] | None = None) -> Path:
    rows = reactions if reactions is not None else _REACTIONS
    path = directory / "uspto50k_retrosim.csv"
    pd.DataFrame(
        {
            "class": [1] * len(rows),
            "id": [f"US{index:08d}" for index in range(len(rows))],
            "rxn_smiles": rows,
        }
    ).to_csv(path, index=False)
    return path


def _published(directory: Path, assignment: dict[str, list[str]]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for split, reactions in assignment.items():
        pd.DataFrame({"class": [1] * len(reactions), "rxn_smiles": reactions}).to_csv(
            directory / f"{split}.csv", index=False
        )
    return directory


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-I", str(_SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=_SCRIPT.parent.parent,
    )


# ── the reproduction itself ───────────────────────────────────────────────────────
def test_the_rule_cuts_each_class_at_eighty_and_ninety_percent_in_file_order() -> None:
    """retrosim's split_data_df with shuffle=False: per class, file order, int() cuts."""
    frame = pd.DataFrame({"class": [1] * 10, "rxn_smiles": _REACTIONS})
    assignment = assign_canonical_split(frame)

    assert list(assignment[:8]) == ["train"] * 8
    assert list(assignment[8:9]) == ["valid"]
    assert list(assignment[9:]) == ["test"]


def test_each_class_is_cut_separately_so_no_class_lands_wholly_in_test() -> None:
    """Stratified by class. A positional split over the whole file would not be.

    The raw file is grouped by reaction class, so cutting globally would put the last classes
    entirely in test. The per-class cut is what prevents that, and it is why the rule can be
    reproduced without a shuffle at all.
    """
    frame = pd.DataFrame({"class": [1] * 10 + [2] * 10, "rxn_smiles": _REACTIONS * 2})
    assignment = assign_canonical_split(frame)

    for class_ in (1, 2):
        rows = assignment[frame["class"] == class_]
        assert sorted(rows.value_counts().to_dict().items()) == [
            ("test", 1),
            ("train", 8),
            ("valid", 1),
        ], f"class {class_} was not cut on its own"


def test_the_published_sizes_are_pinned_so_a_drift_in_the_rule_is_caught() -> None:
    """40008/5001/5007 is the partition published top-k is measured on.

    Verified against a published split file by `scripts/verify_canonical_split.py`, on
    membership and not only on these three integers -- see `results/canonical_split_verification.json`.
    """
    assert CANONICAL_SPLIT_SIZES == {"train": 40008, "valid": 5001, "test": 5007}
    assert sum(CANONICAL_SPLIT_SIZES.values()) == 50016
    assert SPLIT_RULES == ("canonical", "product_hash")


# ── the checker ───────────────────────────────────────────────────────────────────
def test_the_checker_passes_when_membership_agrees(tmp_path: Path) -> None:
    """The case it must PASS. Without this a checker stuck on FAIL looks correct."""
    raw = _raw_csv(tmp_path)
    published = _published(
        tmp_path / "published",
        {"train": _REACTIONS[:8], "valid": _REACTIONS[8:9], "test": _REACTIONS[9:]},
    )

    result = _run(
        "--raw",
        str(raw),
        "--published",
        str(published),
        "--expect-sizes",
        json.dumps(_FIXTURE_SIZES),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "VERDICT=IDENTICAL" in result.stdout


def test_the_checker_fails_when_one_reaction_moves_between_splits(tmp_path: Path) -> None:
    """Equal counts, different membership -- the case three integers cannot detect.

    Both sides have 8/1/1 here. Only the membership differs, which is the whole reason this
    checker exists rather than a size assertion.
    """
    raw = _raw_csv(tmp_path)
    swapped = [*_REACTIONS[:7], _REACTIONS[9], _REACTIONS[8], _REACTIONS[7]]
    published = _published(
        tmp_path / "published",
        {"train": swapped[:8], "valid": swapped[8:9], "test": swapped[9:]},
    )

    result = _run(
        "--raw",
        str(raw),
        "--published",
        str(published),
        "--expect-sizes",
        json.dumps(_FIXTURE_SIZES),
    )

    assert result.returncode == 1, result.stdout + result.stderr
    assert "VERDICT=DIFFERS" in result.stdout


def test_the_checker_fails_when_pointed_at_an_empty_tree(tmp_path: Path) -> None:
    """A missing artefact is the result, not a reason to go and read production.

    If this ever passes, the checker found the published files somewhere other than where it was
    told to look -- which is exactly how the section 7c grid-log fixture bug presented.
    """
    raw = _raw_csv(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()

    result = _run("--raw", str(raw), "--published", str(empty))

    assert result.returncode == 2, result.stdout + result.stderr
    assert "cannot compare" in result.stderr
    assert "VERDICT" not in result.stdout


def test_the_checker_distinguishes_absent_from_differing(tmp_path: Path) -> None:
    """Exit 2 and exit 1 are different answers and a caller must be able to act on each."""
    raw = _raw_csv(tmp_path)
    partial = _published(tmp_path / "partial", {"train": _REACTIONS[:8]})

    result = _run(
        "--raw",
        str(raw),
        "--published",
        str(partial),
        "--expect-sizes",
        json.dumps(_FIXTURE_SIZES),
    )

    assert result.returncode == 2, "a missing valid.csv is absence, not disagreement"
    assert "valid.csv is missing" in result.stderr


def test_a_missing_raw_csv_is_reported_rather_than_traced(tmp_path: Path) -> None:
    result = _run("--raw", str(tmp_path / "nope.csv"), "--published", str(tmp_path))

    assert result.returncode == 2
    assert "missing raw CSV" in result.stderr


@pytest.mark.parametrize("rule", SPLIT_RULES)
def test_every_declared_split_rule_is_accepted_by_load_uspto(rule: str) -> None:
    """The rule names in SPLIT_RULES are the ones load_uspto actually takes.

    A name in the tuple that the function rejects would be a config option that cannot be used,
    which is the shape of every dead switch in CLAUDE.md section 7.
    """
    from admet.feasibility.data import load_uspto

    with pytest.raises((FileNotFoundError, ValueError)) as excinfo:
        load_uspto(Path("/nonexistent-directory-for-this-test"), split_rule=rule)

    assert "split_rule must be one of" not in str(excinfo.value)
