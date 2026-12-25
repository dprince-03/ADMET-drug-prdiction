"""How much of each TDC test split appears in a pretraining corpus.

The question this answers. We enforce strict InChIKey filtering on our own auxiliary data, then
adopt an encoder whose pretraining corpus we did not control and cannot filter. MiniMol was
trained on roughly 6M molecules and ~500M labels from LargeMix, which includes PCBA and other
PubChem bioassay data -- sources that plausibly overlap the 22 TDC test splits.

That is the normal state of every foundation model on this leaderboard, and it is not a reason
to reject one. It is a reason to measure it, because an endpoint where the pretraining corpus
already contains the test molecules is one where a strong score may reflect exposure rather than
generalisation, and nobody reports that number.

What it cannot do. This measures *structure overlap*, not label leakage: a molecule present in
pretraining without the benchmark's own label is weaker evidence than one present with it. The
distinction belongs in any sentence quoting these figures.

Used before the MiniMol results are interpreted, not after. See CLAUDE.md section 1b.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OverlapReport:
    """One endpoint's exposure to a pretraining corpus."""

    dataset: str
    n_test: int
    n_overlapping: int
    corpus: str

    @property
    def fraction(self) -> float:
        return self.n_overlapping / self.n_test if self.n_test else 0.0

    def as_row(self) -> dict[str, object]:
        return {
            "dataset": self.dataset,
            "corpus": self.corpus,
            "n_test": self.n_test,
            "n_overlapping": self.n_overlapping,
            "fraction": self.fraction,
        }


def inchikeys(smiles: list[str]) -> set[str]:
    """Canonical structure keys. Unparseable entries are dropped, not guessed at."""
    from rdkit import Chem
    from rdkit.Chem import inchi

    keys: set[str] = set()
    for item in smiles:
        mol = Chem.MolFromSmiles(item)
        if mol is None:
            continue
        try:
            keys.add(str(inchi.MolToInchiKey(mol)))
        except Exception:  # RDKit raises a bare Exception when InChI generation fails
            continue
    return keys


def skeleton_keys(keys: set[str]) -> set[str]:
    """The first block of an InChIKey -- the connectivity layer.

    Matching on the full key misses stereoisomers, salt forms and tautomers of a test compound,
    which are the same scaffold measured a slightly different way. The connectivity block catches
    those. Reported alongside the exact count, never instead of it: the two numbers bracket the
    answer rather than one replacing the other.
    """
    return {key.split("-")[0] for key in keys if key}


def overlap_for_dataset(
    *,
    dataset: str,
    test_smiles: list[str],
    corpus_keys: set[str],
    corpus_name: str,
    connectivity_only: bool = False,
) -> OverlapReport:
    test_keys = inchikeys(test_smiles)
    if connectivity_only:
        test_keys = skeleton_keys(test_keys)
        corpus_keys = skeleton_keys(corpus_keys)
    return OverlapReport(
        dataset=dataset,
        n_test=len(test_keys),
        n_overlapping=len(test_keys & corpus_keys),
        corpus=corpus_name,
    )


def write_report(reports: list[OverlapReport], path: Path) -> pd.DataFrame:
    """Committed, like the drop and contamination logs -- it is a result, not an intermediate."""
    frame = pd.DataFrame([report.as_row() for report in reports])
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)
    logger.info("pretraining overlap -> %s", path)
    return frame
