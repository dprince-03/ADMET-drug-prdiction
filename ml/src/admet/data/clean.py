"""Parse, sanitise, canonicalise, key, deduplicate, scaffold, tag.

Step order is load-bearing: canonicalisation happens before tokenisation, deduplication and
storage, always (04-DATA). Every removed molecule is written to the drop log with a reason --
the phase 1 gate requires the drop count per dataset to be explainable, which means "it dropped
41 rows" is not an acceptable answer on its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd


@dataclass(frozen=True)
class Drop:
    """One rejected molecule and why. Serialised to ``paths.drop_log``."""

    dataset: str
    smiles: str
    reason: str


def clean_dataset(
    frame: pd.DataFrame,
    *,
    config: object,
    dataset: str,
) -> tuple[pd.DataFrame, list[Drop]]:
    """Clean one endpoint. Returns the surviving rows and the drops, never a silent subset."""
    raise NotImplementedError


def write_drop_log(drops: list[Drop], path: Path) -> str:
    """Append drops and return the log's content hash, recorded per run (R-4)."""
    raise NotImplementedError
