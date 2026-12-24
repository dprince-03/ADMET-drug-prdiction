"""ECFP4, 2048 bits, radius 2, reshaped to [1, 32, 64] for the CNN branch.

``32 * 64`` must equal ``n_bits``; the featuriser asserts it rather than trusting two config
values to stay in step.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt


def featurise_fingerprint(smiles: str, *, config: object) -> npt.NDArray[np.uint8]:
    """Return the fingerprint already reshaped to the configured CNN input shape."""
    raise NotImplementedError
