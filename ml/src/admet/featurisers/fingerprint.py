"""ECFP4, 2048 bits, radius 2, reshaped to [1, 32, 64] for the CNN branch.

``32 * 64`` must equal ``n_bits``; the featuriser asserts it rather than trusting two config
values to stay in step.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import numpy.typing as npt
from rdkit import Chem
from rdkit.Chem import rdFingerprintGenerator


def _cfg(config: Any, key: str, default: Any) -> Any:
    """Read one key from an OmegaConf node, dict or object."""
    if isinstance(config, dict):
        return config.get(key, default)
    return getattr(config, key, default)


def _fingerprint_config(config: Any) -> tuple[int, int, tuple[int, ...], bool]:
    """Resolve (radius, n_bits, shape, count_simulation), defaulting to the documented ECFP4."""
    node = config
    if config is not None:
        candidate = (
            config.get("fingerprint", None)
            if isinstance(config, dict)
            else getattr(config, "fingerprint", None)
        )
        if candidate is not None:
            node = candidate
    if node is None:
        return 2, 2048, (1, 32, 64), False
    radius = int(_cfg(node, "radius", 2))
    n_bits = int(_cfg(node, "n_bits", 2048))
    shape = tuple(int(v) for v in _cfg(node, "shape", (1, 32, 64)))
    counts = bool(_cfg(node, "count_simulation", False))
    return radius, n_bits, shape, counts


def featurise_fingerprint(smiles: str, *, config: Any = None) -> npt.NDArray[np.uint8]:
    """Return the fingerprint already reshaped to the configured CNN input shape.

    Reshaping here rather than in the model keeps the stored features ready to batch, and means
    the shape assertion runs once per molecule at featurisation time instead of surfacing as a
    dimension error partway through a training run.
    """
    radius, n_bits, shape, count_simulation = _fingerprint_config(config)

    expected = int(np.prod(shape))
    if expected != n_bits:
        raise ValueError(
            f"fingerprint shape {tuple(shape)} holds {expected} values but n_bits is {n_bits}; "
            f"the two config entries have drifted apart"
        )

    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError(f"unparseable SMILES: {smiles!r}")
    # An empty string parses to a VALID molecule with no atoms, not to None. Without this check
    # it would yield an all-zero fingerprint and train quietly on nothing.
    if mol.GetNumAtoms() == 0:
        raise ValueError(f"SMILES has no atoms: {smiles!r}")

    generator = rdFingerprintGenerator.GetMorganGenerator(
        radius=radius,
        fpSize=n_bits,
        countSimulation=count_simulation,
    )
    bit_vector = generator.GetFingerprintAsNumPy(mol)
    reshaped: npt.NDArray[np.uint8] = bit_vector.astype(np.uint8).reshape(shape)
    return reshaped


def featurise_fingerprint_flat(smiles: str, *, config: Any = None) -> npt.NDArray[np.uint8]:
    """The same bits, left flat. This is what the XGBoost baseline consumes.

    The tree baseline has no notion of spatial locality, so the 32x64 arrangement would be
    meaningless to it -- and reshaping back and forth invites an axis bug for no benefit.
    """
    return featurise_fingerprint(smiles, config=config).reshape(-1)
