"""XGBoost on ECFP4 + RDKit descriptors. The number every neural result is judged against.

On the TDC leaderboard a tuned gradient-boosted tree ranks first on roughly half the 22 tasks.
Expect it to win often, and report it when it does (CLAUDE.md section 4).
"""

from __future__ import annotations

from pathlib import Path


def train_baseline(dataset: str, *, seed: int, params: dict[str, object]) -> dict[str, float]:
    """Train and evaluate one endpoint at one seed. Tuned against validation only."""
    raise NotImplementedError


def write_results(rows: list[dict[str, object]], path: Path) -> None:
    """Append to ``results/baseline.parquet``; committed per R-5."""
    raise NotImplementedError
