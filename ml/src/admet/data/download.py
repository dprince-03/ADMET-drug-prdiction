"""Pull the 22 ADMET benchmarks from TDC. PyTDC is the only label source (ADR-0003).

Raw files land in ``paths.raw`` and are never edited in place. Re-running is idempotent.
"""

from __future__ import annotations

from pathlib import Path


def download_all(raw_dir: Path, force: bool = False) -> list[str]:
    """Download every benchmark in ``admet_group``; return the names retrieved."""
    raise NotImplementedError


def download_one(name: str, raw_dir: Path, force: bool = False) -> Path:
    """Download a single benchmark by its TDC identifier, verbatim."""
    raise NotImplementedError
