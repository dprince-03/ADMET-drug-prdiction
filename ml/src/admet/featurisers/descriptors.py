"""RDKit descriptors as INPUT FEATURES. Never as labels.

MolWt, MolLogP, TPSA, NumHDonors, NumHAcceptors, QED, SAscore and every other RDKit descriptor
are permitted here and forbidden as ``y`` (CLAUDE.md section 1). The 2024 version of this project
trained a network to reproduce five of them while handing it the function's own input, reported
MAE 0.2134, and had learned a calculator.

``test_no_computed_labels.py`` enforces the rule. This docstring explains it at the one place
someone would be tempted to break it.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
from sklearn.preprocessing import StandardScaler


def featurise_descriptors(smiles: str, *, config: object) -> npt.NDArray[np.float64]:
    """Compute the descriptor vector for one molecule."""
    raise NotImplementedError


def fit_scaler(train_descriptors: npt.NDArray[np.float64]) -> StandardScaler:
    """Fit on the TRAIN FOLD ONLY, then apply to validation and test (CLAUDE.md section 6).

    Fitting before splitting is the most common silent leak in this field.
    """
    raise NotImplementedError
