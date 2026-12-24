"""Lightning DataModule over the featurised layer.

Reads features from disk; never featurises on the fly. Featurisation is deterministic given the
featuriser config, so computing it per run would only burn CPU and risk drift between runs.
"""

from __future__ import annotations

import lightning as L


class AdmetDataModule(L.LightningDataModule):
    """One endpoint, one seed. Masked targets for absent labels."""

    def __init__(self, *, dataset: str, seed: int, batch_size: int = 64) -> None:
        raise NotImplementedError
