"""The LightningModule. Assembles branches, gate, trunk and heads from config.

Turning a branch off is a config change, not a code change:
``admet train model model=fusion_all model.branches='[gnn,cnn]'``.
"""

from __future__ import annotations

import lightning as L
import torch


class AdmetLitModule(L.LightningModule):
    """Early stopping and model selection monitor VALIDATION, never test (CLAUDE.md section 5)."""

    def __init__(self, **config: object) -> None:
        raise NotImplementedError

    def training_step(self, batch: object, batch_idx: int) -> torch.Tensor:
        raise NotImplementedError

    def validation_step(self, batch: object, batch_idx: int) -> torch.Tensor:
        raise NotImplementedError

    def test_step(self, batch: object, batch_idx: int) -> torch.Tensor:
        """Touched once, per seed, per endpoint, at the very end."""
        raise NotImplementedError
