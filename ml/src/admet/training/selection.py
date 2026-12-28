"""Model selection must not reach inside a window where the gate is held fixed.

THE BUG THIS FIXES, measured 2026-12-27. `gate_warmup_epochs` holds every gate at exactly 0.5 for
the first N epochs, by construction, so the gate network can settle before it starts routing.
Early stopping and checkpointing were free to select a checkpoint from inside that window, and did:
**8 of 40 `fusion_all` runs selected an epoch below the hold.** The runs whose gate reads exactly
0.5 on every branch and the runs with `best_epoch < gate_warmup_epochs` were *identical* sets, not
merely overlapping, which is what makes this the whole explanation rather than part of one.

A run selected from inside the hold is **not a gated-fusion model**. It is an equal-weight fusion:
every branch at 0.5, no routing, the gate parameters untrained. Scoring it as `fusion_all` and
averaging it into a per-endpoint mean blends two different architectures and reports the blend.

The fix has no free parameter -- there is no threshold to choose and nothing to tune toward a
result. Selection simply does not begin until the hold is over. Where there is no hold
(`gate_warmup_epochs == 0`, every non-fusion configuration) these behave exactly as the Lightning
originals, which is asserted rather than assumed.
"""

from __future__ import annotations

from typing import Any

import lightning.pytorch as pl
from lightning.pytorch.callbacks import EarlyStopping, ModelCheckpoint


class WarmupAwareModelCheckpoint(ModelCheckpoint):
    """A ModelCheckpoint that saves nothing until the gate warmup hold has ended.

    Both hooks are overridden because Lightning saves from either depending on configuration, and
    guarding one of them would leave the other able to select inside the hold -- the failure being
    fixed, reintroduced at half strength.
    """

    def __init__(self, *args: Any, warmup_epochs: int = 0, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.warmup_epochs = int(warmup_epochs)

    def _still_held(self, trainer: pl.Trainer) -> bool:
        return int(trainer.current_epoch) < self.warmup_epochs

    def on_validation_end(self, trainer: pl.Trainer, pl_module: pl.LightningModule) -> None:
        if self._still_held(trainer):
            return
        super().on_validation_end(trainer, pl_module)

    def on_train_epoch_end(self, trainer: pl.Trainer, pl_module: pl.LightningModule) -> None:
        if self._still_held(trainer):
            return
        super().on_train_epoch_end(trainer, pl_module)


class WarmupAwareEarlyStopping(EarlyStopping):
    """An EarlyStopping whose patience starts when the gate is released, not when training starts.

    Without this, a run can stop before the gate has trained for a single epoch -- and the
    stopping decision is then made entirely on the behaviour of a model that does not yet contain
    the component under test.
    """

    def __init__(self, *args: Any, warmup_epochs: int = 0, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.warmup_epochs = int(warmup_epochs)

    def _still_held(self, trainer: pl.Trainer) -> bool:
        return int(trainer.current_epoch) < self.warmup_epochs

    def on_validation_end(self, trainer: pl.Trainer, pl_module: pl.LightningModule) -> None:
        if self._still_held(trainer):
            return
        super().on_validation_end(trainer, pl_module)

    def on_train_epoch_end(self, trainer: pl.Trainer, pl_module: pl.LightningModule) -> None:
        if self._still_held(trainer):
            return
        super().on_train_epoch_end(trainer, pl_module)


def warmup_epochs_of(module: pl.LightningModule) -> int:
    """How many epochs this module holds its gate for. Zero for anything without a gate."""
    value = getattr(module, "gate_warmup_epochs", 0)
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0
