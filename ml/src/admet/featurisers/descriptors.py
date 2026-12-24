"""RDKit descriptors as INPUT FEATURES. Never as labels.

MolWt, MolLogP, TPSA, NumHDonors, NumHAcceptors, QED, SAscore and every other RDKit descriptor
are permitted here and forbidden as ``y`` (CLAUDE.md section 1). The 2024 version of this project
trained a network to reproduce five of them while handing it the function's own input, reported
MAE 0.2134, and had learned a calculator.
"""

from __future__ import annotations

import logging

import numpy as np
import numpy.typing as npt
from rdkit import Chem
from rdkit.Chem import Descriptors
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger(__name__)

#: Every descriptor RDKit exposes, in a fixed order. Sorted by name so the column order is stable
#: across RDKit versions: the default registry order is insertion order, which shifts when the
#: library adds a descriptor, silently permuting a saved scaler's columns against new features.
DESCRIPTOR_NAMES: tuple[str, ...] = tuple(sorted(name for name, _ in Descriptors.descList))

_DESCRIPTOR_FUNCTIONS = dict(Descriptors.descList)


def descriptor_names() -> tuple[str, ...]:
    """The descriptor column names, in the order :func:`featurise_descriptors` returns them."""
    return DESCRIPTOR_NAMES


def featurise_descriptors(
    smiles: str,
    *,
    config: object = None,  # noqa: ARG001 - interface symmetry with the other featurisers
) -> npt.NDArray[np.float64]:
    """Compute the descriptor vector for one molecule.

    A descriptor that raises or returns a non-finite value on a valid molecule becomes NaN here
    rather than taking the molecule down with it. Which columns are then dropped is decided over
    the whole training fold by :func:`select_columns`, not per molecule -- dropping per molecule
    would give different rows different widths.
    """
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError(f"unparseable SMILES: {smiles!r}")
    # As in fingerprint.py: "" parses to a valid atom-less molecule, whose descriptors are a
    # vector of zeros that looks like a real feature vector.
    if mol.GetNumAtoms() == 0:
        raise ValueError(f"SMILES has no atoms: {smiles!r}")

    values = np.empty(len(DESCRIPTOR_NAMES), dtype=np.float64)
    for index, name in enumerate(DESCRIPTOR_NAMES):
        try:
            value = float(_DESCRIPTOR_FUNCTIONS[name](mol))
        except (ValueError, ZeroDivisionError, OverflowError, RuntimeError):
            value = np.nan
        values[index] = value if np.isfinite(value) else np.nan
    return values


#: Descriptors above this magnitude are numerically unusable as model inputs. RDKit's ``Ipc`` is
#: the reason the bound exists: it is a product of adjacency-matrix eigenvalues, so it grows
#: exponentially with molecule size and reaches 3.6e31 on lipophilicity_astrazeneca -- twenty-seven
#: orders of magnitude above the next largest descriptor (BertzCT, ~4e3). Standardising does not
#: rescue it: the distribution is so heavy-tailed that a single test molecule still lands many
#: standard deviations out, and a linear fit on the scaled matrix diverges to R^2 ~ -1e12.
#:
#: The bound is deliberately generous. It removes columns that are broken as features, not columns
#: that are merely large.
MAX_ABS_DESCRIPTOR = 1e12


def select_columns(
    train_descriptors: npt.NDArray[np.float64],
    *,
    drop_non_finite: bool = True,
    drop_constant: bool = True,
    max_abs: float = MAX_ABS_DESCRIPTOR,
) -> npt.NDArray[np.bool_]:
    """Which descriptor columns to keep, decided on the TRAINING FOLD ONLY.

    Returns a boolean mask over :data:`DESCRIPTOR_NAMES`. Deciding this on the training fold is
    the same rule as fitting the scaler there: a column kept because it varies in test, or dropped
    because it is constant in test, is test-set structure reaching the model's input space.
    """
    if train_descriptors.ndim != 2:
        raise ValueError(
            f"expected a 2-D array of descriptors, got shape {train_descriptors.shape}"
        )

    keep = np.ones(train_descriptors.shape[1], dtype=bool)

    if drop_non_finite:
        keep &= np.isfinite(train_descriptors).all(axis=0)

    if drop_constant:
        with np.errstate(invalid="ignore"):
            spread = np.nanmax(train_descriptors, axis=0) - np.nanmin(train_descriptors, axis=0)
        keep &= np.nan_to_num(spread, nan=0.0) > 0.0

    if max_abs is not None and max_abs > 0:
        with np.errstate(invalid="ignore"):
            magnitude = np.nanmax(np.abs(train_descriptors), axis=0)
        exploding = np.nan_to_num(magnitude, nan=0.0) > max_abs
        if exploding.any():
            names = [DESCRIPTOR_NAMES[i] for i in np.flatnonzero(exploding)]
            logger.warning(
                "descriptors: dropping %s -- magnitude exceeds %.0e and the column is "
                "numerically unusable as a model input",
                ", ".join(names),
                max_abs,
            )
        keep &= ~exploding

    dropped = int((~keep).sum())
    if dropped:
        logger.info(
            "descriptors: keeping %d of %d columns (%d dropped as non-finite, constant or "
            "numerically unusable)",
            int(keep.sum()),
            len(keep),
            dropped,
        )
    return keep


def fit_scaler(train_descriptors: npt.NDArray[np.float64]) -> StandardScaler:
    """Fit on the TRAIN FOLD ONLY, then apply to validation and test (CLAUDE.md section 6).

    Fitting before splitting is the most common silent leak in this field.
    """
    if train_descriptors.ndim != 2:
        raise ValueError(
            f"expected a 2-D array of descriptors, got shape {train_descriptors.shape}"
        )
    if not np.isfinite(train_descriptors).all():
        raise ValueError(
            "descriptor matrix contains non-finite values; apply select_columns() before fitting "
            "so the scaler's statistics are not poisoned by an inf or NaN"
        )
    scaler = StandardScaler()
    scaler.fit(train_descriptors)
    return scaler


def apply_scaler(
    scaler: StandardScaler, descriptors: npt.NDArray[np.float64]
) -> npt.NDArray[np.float64]:
    """Apply a fitted scaler. Never fits -- that is the whole point of the split in this module."""
    transformed: npt.NDArray[np.float64] = scaler.transform(descriptors)
    return transformed
