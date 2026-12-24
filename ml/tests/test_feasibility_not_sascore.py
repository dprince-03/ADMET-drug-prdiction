"""The same failure as test_no_computed_labels, feasibility edition.

The feasibility model must learn retrosynthesis from USPTO-50k, not regress ``sascorer``.
SAscore is a deterministic function of the molecule; predicting it from the molecule is the 2024
mistake wearing a different hat.
"""

from __future__ import annotations


def test_feasibility_target_is_a_reaction_not_a_score() -> None:
    """Training targets must be reactant SMILES, never a scalar synthesisability score."""
    raise NotImplementedError


def test_sascorer_is_not_imported_by_feasibility_training() -> None:
    raise NotImplementedError
