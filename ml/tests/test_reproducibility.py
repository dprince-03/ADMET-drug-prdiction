"""R-1: two runs of the same config and seed produce identical metrics.

Enforced on a small config, because enforcing it on a real one would cost GPU hours per CI run.
"""

from __future__ import annotations


def test_same_config_and_seed_gives_identical_metrics() -> None:
    raise NotImplementedError
