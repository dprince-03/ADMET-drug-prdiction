"""Checkpoint -> ``artifacts/v<MAJOR.MINOR.PATCH>/`` plus a model card.

An export without a model card is not an export: the card is what tells a reader which endpoints
the model is trusted on and which it is not. 14-MODEL-ARTIFACTS defines the contents.
"""

from __future__ import annotations

from pathlib import Path


def export_version(version: str, checkpoints: dict[str, Path], out_root: Path) -> Path:
    """Assemble a servable artefact directory and write its model card.

    Fails rather than writing a partial version: a half-exported directory that the loader can
    still open is worse than no directory at all.
    """
    raise NotImplementedError
