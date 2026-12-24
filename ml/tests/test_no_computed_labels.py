"""The failure that sank the previous version.

The 2024 implementation trained a network to predict MolWt, MolLogP, TPSA, NumHDonors and
NumHAcceptors -- five deterministic RDKit functions of the same SMILES string the network
received. It reported MAE 0.2134 and had learned a calculator.

This test exists so that cannot happen again without a red build. It is the most important test
in the repository.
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

FORBIDDEN_AS_LABELS = (
    "MolWt",
    "ExactMolWt",
    "MolLogP",
    "TPSA",
    "NumHDonors",
    "NumHAcceptors",
    "QED",
    "SAscore",
    "NumRotatableBonds",
)


def test_no_rdkit_descriptor_is_used_as_a_target() -> None:
    """No label column in any processed dataset may be an RDKit descriptor name."""
    raise NotImplementedError


def test_label_producing_code_does_not_import_druglikeness() -> None:
    """``admet.chem.druglikeness`` must not appear in the import graph of label-producing code.

    Structural enforcement: the rule holds even if someone forgets why it exists.
    """
    raise NotImplementedError


def test_labels_are_not_reproducible_from_input_alone() -> None:
    """A trivial RDKit-only model must NOT achieve near-perfect score on any endpoint.

    If it does, the labels are computed rather than measured, whatever their column is called.
    """
    raise NotImplementedError
