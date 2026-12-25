"""QED, Lipinski violations, SAscore, and the rest -- all deterministic RDKit output.

These are displayed under a "computed, not predicted" label in the UI, deliberately. Conflating
them with model predictions is the exact confusion that produced the 2024 result.

Nothing here is a model. Nothing here is ever a training target.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from rdkit import Chem
from rdkit.Chem import QED, Crippen, Descriptors, Lipinski

_SASCORER: Any = None


@dataclass(frozen=True)
class DrugLikeness:
    qed: float
    lipinski_violations: int  # 0-4
    sascore: float
    molecular_weight: float
    logp: float
    tpsa: float


def _sascorer() -> Any:
    """RDKit's SAscore, which ships in Contrib rather than on the import path.

    Imported lazily and cached: the module loads a fragment-score table from disk, which is
    wasted work for any caller that never asks for SAscore.
    """
    global _SASCORER
    if _SASCORER is None:
        import sys

        from rdkit.Chem import RDConfig

        contrib = str(Path(RDConfig.RDContribDir) / "SA_Score")
        if contrib not in sys.path:
            sys.path.append(contrib)
        # Not importable until the Contrib path above is on sys.path, so mypy
        # cannot resolve it statically.
        import sascorer  # type: ignore[import-not-found]

        _SASCORER = sascorer
    return _SASCORER


def compute(smiles: str) -> DrugLikeness:
    """Compute, in microseconds, from the same SMILES the model receives.

    Every value here is a deterministic function of the molecule. That is precisely why none of
    them may ever be a training target (CLAUDE.md section 1) -- and why they are returned in a
    field of their own, separate from predictions, all the way out to the API.
    """
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None or molecule.GetNumAtoms() == 0:
        raise ValueError(f"could not parse SMILES: {smiles!r}")

    weight = Descriptors.ExactMolWt(molecule)
    logp = Crippen.MolLogP(molecule)
    donors = Lipinski.NumHDonors(molecule)
    acceptors = Lipinski.NumHAcceptors(molecule)

    # Lipinski's rule of five: each breach counts one violation, four possible.
    violations = sum(
        (weight > 500.0, logp > 5.0, donors > 5, acceptors > 10)
    )

    return DrugLikeness(
        qed=float(QED.qed(molecule)),
        lipinski_violations=int(violations),
        sascore=float(_sascorer().calculateScore(molecule)),
        molecular_weight=float(weight),
        logp=float(logp),
        tpsa=float(Descriptors.TPSA(molecule)),
    )


def describe(smiles: str) -> dict[str, float | int]:
    """`compute`, as a plain dict for the API layer."""
    return asdict(compute(smiles))
