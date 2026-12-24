"""R-1: two runs of the same config and seed produce identical metrics.

Enforced on a small config, because enforcing it on a real one would cost GPU hours per CI run.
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


def test_same_config_and_seed_gives_identical_metrics() -> None:
    raise NotImplementedError
