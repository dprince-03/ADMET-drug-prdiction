"""Known-molecule shapes. One of the three critical phase 1 tests.

Aspirin round-trips to 13 nodes, 26 directed edges, the configured token length and the
configured fingerprint shape. The expected values are read from the featuriser config, so
changing a dimension moves the expectation with it rather than breaking the test spuriously.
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


def test_aspirin_graph_shape(aspirin: str) -> None:
    """13 nodes, 26 directed edges, 9 node features, 4 edge features."""
    raise NotImplementedError


def test_aspirin_token_length(aspirin: str) -> None:
    """Padded to ``tokens.max_len`` with a mask marking the real tokens."""
    raise NotImplementedError


def test_aspirin_fingerprint_shape(aspirin: str) -> None:
    """Reshaped to ``fingerprint.shape``, whose product equals ``n_bits``."""
    raise NotImplementedError


def test_unparseable_smiles_raises_rather_than_returning_empty(aspirin: str) -> None:
    """A broken SMILES must raise. An empty graph would train quietly on nothing."""
    raise NotImplementedError
