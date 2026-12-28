"""The same failure as test_no_computed_labels, feasibility edition.

The feasibility model must learn retrosynthesis from USPTO-50k, not regress ``sascorer``.
SAscore is a deterministic function of the molecule; predicting it from the molecule is the 2024
mistake wearing a different hat.

No longer xfail: USPTO-50k is downloaded and parsed, so these guarantees are testable.
"""

from __future__ import annotations

import inspect
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from admet.feasibility import data as feasibility_data
from admet.feasibility.data import (
    parse_reaction_smiles,
    strip_atom_mapping,
    write_processed,
)
from admet.feasibility.scoring import Candidate, score_beam
from admet.feasibility.tokeniser import tokenise_reaction

MAPPED = (
    "[CH3:1][C:2](=[O:3])[OH:4].[NH2:5][c:6]1[cH:7][cH:8][cH:9][cH:10][cH:11]1"
    ">>[CH3:1][C:2](=[O:3])[NH:5][c:6]1[cH:7][cH:8][cH:9][cH:10][cH:11]1"
)


def test_feasibility_target_is_a_reaction_not_a_score() -> None:
    """Training targets must be reactant SMILES, never a scalar synthesisability score."""
    parsed = parse_reaction_smiles(MAPPED)
    assert parsed is not None
    product, reactants = parsed

    # The target is a string describing molecules, not a number.
    assert isinstance(reactants, str)
    assert not reactants.replace(".", "").replace("-", "").isdigit()
    # And it is a real, parseable set of molecules.
    from rdkit import Chem

    for part in reactants.split("."):
        assert Chem.MolFromSmiles(part) is not None

    # The product is the input and the reactants are the answer, not the other way round.
    assert product != reactants


def test_write_processed_refuses_a_numeric_target(tmp_path: Path) -> None:
    """The guard that would have caught the 2024 mistake, had it existed then."""
    frame = pd.DataFrame({"product": ["CCO"], "reactants": [2.47]})
    with pytest.raises(ValueError, match="never a synthesisability score"):
        write_processed(frame, tmp_path / "bad.parquet")


def test_sascorer_is_not_imported_by_feasibility_training() -> None:
    """Importing the feasibility stack must not pull in sascorer.

    Checked in a subprocess: the rest of the suite imports `admet.chem.druglikeness`, which
    loads sascorer legitimately for the computed-values panel, so an in-process check would
    report that import and fail for the wrong reason.
    """
    source = (
        "import sys;"
        "import admet.feasibility.data, admet.feasibility.tokeniser,"
        " admet.feasibility.scoring, admet.feasibility.seq2seq;"
        "print('sascorer' in sys.modules)"
    )
    finished = subprocess.run(
        [sys.executable, "-c", source], capture_output=True, text=True, check=False
    )
    assert finished.returncode == 0, finished.stderr
    assert finished.stdout.strip() == "False", (
        "the feasibility stack imported sascorer; its target is a reaction, not a score"
    )


def test_no_feasibility_module_calls_sascorer() -> None:
    """No feasibility module may CALL sascorer, whatever its prose says about it.

    Checks the parsed syntax tree, not the text. An earlier version of this test grepped for the
    string and flagged the very docstrings that state the rule -- it was testing prose, which is
    both noisy and beside the point. What matters is whether the code computes a score and uses
    it as a target, and a call is the thing to look for.
    """
    import ast

    root = Path(feasibility_data.__file__).parent
    offenders: list[str] = []

    for path in root.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = ast.unparse(node.func).lower()
                if "sascor" in name or "calculatescore" in name:
                    offenders.append(f"{path.name}:{node.lineno}: {ast.unparse(node)}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if "sascor" in alias.name.lower():
                        offenders.append(f"{path.name}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and "sascor" in (node.module or "").lower():
                offenders.append(f"{path.name}:{node.lineno}: from {node.module}")

    assert not offenders, f"feasibility code computes SAscore: {offenders}"


def test_atom_mapping_is_stripped_before_tokenisation() -> None:
    """Mapping states which product atom came from which reactant -- it leaks the answer."""
    assert ":1]" in MAPPED
    parsed = parse_reaction_smiles(MAPPED)
    assert parsed is not None
    product, reactants = parsed
    assert ":1]" not in product
    assert ":1]" not in reactants
    assert strip_atom_mapping("[CH3:12]") == "[CH3]"


def test_reaction_tokeniser_keeps_the_component_separator() -> None:
    """A decoder that cannot emit `.` can only ever propose a single-reactant disconnection."""
    assert "." in tokenise_reaction("CCO.CCN")


def test_tokeniser_agrees_with_the_molecule_tokeniser() -> None:
    """Two subsystems disagreeing about what a molecule is would be a slow, confusing bug."""
    from admet.featurisers.tokens import tokenise

    assert tokenise_reaction("CCO") == tokenise("CCO")


def test_verdict_has_no_numeric_score() -> None:
    """One retrosynthetic step cannot support a number about full synthesisability."""
    verdict = score_beam([Candidate(reactants="CCO.CCN", confidence=0.9)])
    assert verdict.verdict in {"feasible", "one_step_short", "route_proposed", "unknown"}
    assert not hasattr(verdict, "score")
    assert verdict.caveat


def test_invalid_beam_candidates_are_skipped_not_returned() -> None:
    """Handing a chemist an unparseable reactant would discredit every other output."""
    verdict = score_beam(
        [
            Candidate(reactants="this-is-not-a-molecule", confidence=0.99),
            Candidate(reactants="CCO", confidence=0.5),
        ]
    )
    assert verdict.reactants == ["CCO"]


def test_an_empty_beam_is_unknown_not_a_guess() -> None:
    verdict = score_beam([])
    assert verdict.verdict == "unknown"
    assert verdict.reactants == []


def test_low_confidence_is_unknown() -> None:
    assert score_beam([Candidate(reactants="CCO", confidence=0.01)]).verdict == "unknown"


def test_building_blocks_decide_feasible_versus_one_step_short() -> None:
    candidates = [Candidate(reactants="CCO", confidence=0.9)]
    assert score_beam(candidates, building_blocks=frozenset({"CCO"})).verdict == "feasible"
    assert score_beam(candidates, building_blocks=frozenset()).verdict == "one_step_short"


def test_load_uspto_documents_that_its_split_is_not_canonical() -> None:
    """Published top-k numbers use the Liu et al. partition; ours is hashed from the id.

    The docstring is the warning a reader gets before comparing against a paper, so its absence
    is a real defect rather than a style complaint.
    """
    doc = inspect.getdoc(feasibility_data.load_uspto) or ""
    assert "not" in doc.lower() and "canonical" in doc.lower()


# ------------------------------------------------- the documented preprocessing (13-FEASIBILITY §3)


def _raw(tmp_path: Path, rows: list[dict[str, object]]) -> Path:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    pd.DataFrame(rows).to_csv(raw_dir / "uspto50k_retrosim.csv", index=False)
    return raw_dir


def test_split_is_keyed_on_the_product_so_routes_cannot_straddle_it() -> None:
    """Two routes to the same molecule must land in the same split."""
    from admet.feasibility.data import _assign_split

    assert _assign_split("CC(=O)Oc1ccccc1C(=O)O") == _assign_split("CC(=O)Oc1ccccc1C(=O)O")


def test_reactions_with_more_than_two_reactants_are_dropped(tmp_path: Path) -> None:
    """13-FEASIBILITY §3 step 3: rare, and they dominate the error."""
    from admet.feasibility.data import load_uspto

    raw = _raw(
        tmp_path,
        [
            {"id": "a", "class": 1, "rxn_smiles": "CCO.CCN.CCC.CCCC>>CC(=O)OCC"},
            {"id": "b", "class": 1, "rxn_smiles": "CCO.CCN>>CC(=O)OCC"},
        ],
    )
    frame = load_uspto(raw)
    assert len(frame) == 1
    assert frame["reaction_id"].tolist() == ["b"]


def test_duplicate_reactions_are_dropped(tmp_path: Path) -> None:
    """Step 4. A duplicate is a free extra copy of one example, which quietly reweights it."""
    from admet.feasibility.data import load_uspto

    raw = _raw(
        tmp_path,
        [
            {"id": "a", "class": 1, "rxn_smiles": "CCO.CCN>>CC(=O)OCC"},
            {
                "id": "b",
                "class": 1,
                "rxn_smiles": "OCC.NCC>>CC(=O)OCC",
            },  # same, written differently
        ],
    )
    assert len(load_uspto(raw)) == 1


def test_drop_counts_are_written(tmp_path: Path) -> None:
    """Step 6: a shrinking dataset should be visible in a file, not inferred."""
    from admet.feasibility.data import load_uspto

    raw = _raw(
        tmp_path,
        [
            {"id": "a", "class": 1, "rxn_smiles": "CCO.CCN.CCC.CCCC>>CC(=O)OCC"},
            {"id": "b", "class": 1, "rxn_smiles": "CCO.CCN>>CC(=O)OCC"},
        ],
    )
    log = tmp_path / "logs" / "uspto_drops.csv"
    load_uspto(raw, drop_log=log)

    counts = dict(pd.read_csv(log).itertuples(index=False, name=None))
    assert counts["too_many_reactants"] == 1
    assert counts["kept"] == 1


def test_overlong_reactions_are_dropped_not_truncated(tmp_path: Path) -> None:
    """A truncated SMILES is not a molecule."""
    from admet.feasibility.data import MAX_TOKENS, load_uspto

    long_chain = "C" * (MAX_TOKENS + 40)
    raw = _raw(tmp_path, [{"id": "a", "class": 1, "rxn_smiles": f"CCO.CCN>>{long_chain}O"}])
    assert len(load_uspto(raw)) == 0
