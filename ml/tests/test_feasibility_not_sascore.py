"""The same failure as test_no_computed_labels, feasibility edition.

The feasibility model must learn retrosynthesis from USPTO-50k, not regress ``sascorer``.
SAscore is a deterministic function of the molecule; predicting it from the molecule is the 2024
mistake wearing a different hat.
"""

from __future__ import annotations

import pytest

# Declared-pending, not suppressed. These tests describe guarantees phase 1 must deliver; until
# the implementation lands they raise NotImplementedError, and pytest reports them as XFAIL with
# a visible count rather than as failures. strict=False so that the moment one genuinely passes
# it is reported as XPASS instead of silently going green.
#
# Remove this marker as each guarantee is implemented. A green suite that asserts nothing would
# be worse than a red one; an explicitly pending suite is neither.
pytestmark = pytest.mark.xfail(
    reason="phase 1 not yet implemented", strict=False, raises=NotImplementedError
)


def test_feasibility_target_is_a_reaction_not_a_score() -> None:
    """Training targets must be reactant SMILES, never a scalar synthesisability score."""
    raise NotImplementedError


def test_sascorer_is_not_imported_by_feasibility_training() -> None:
    raise NotImplementedError
