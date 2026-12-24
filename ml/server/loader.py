"""Loads checkpoints and model cards at startup. Fails loudly if a card is missing.

A checkpoint without its model card is refused rather than served. The card states which
endpoints the model is trusted on; serving predictions without it means serving numbers whose
reliability nobody can look up.

Models are loaded once at process start, not per request -- the 500 ms latency budget
(02-SRS NFR-7) excludes model load precisely because it happens once.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LoadedModel:
    version: str
    endpoints: list[str]
    card: dict[str, object]


def load_version(artifacts_root: Path, version: str) -> LoadedModel:
    """Load one artefact version. Raises if the card is absent or lists unknown endpoints."""
    raise NotImplementedError
