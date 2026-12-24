"""The 550-run grid: 5 configs x 22 endpoints x 5 seeds.

Resumable -- a completed (dataset, config, seed) triple is skipped -- because this runs overnight
on a laptop that may throttle or sleep. The ablation winner is never selected by test score.
"""

from __future__ import annotations

from pathlib import Path


def is_complete(dataset: str, config: str, seed: int, results: Path) -> bool:
    """True if this triple already has a row, so the grid can resume safely."""
    raise NotImplementedError


def append_row(row: dict[str, object], results: Path) -> None:
    """One row per run into ``results/ablation.parquet``."""
    raise NotImplementedError
