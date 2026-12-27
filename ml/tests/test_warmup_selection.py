"""Selection must not reach inside the gate warmup hold.

Written under CLAUDE.md 7c, which exists because the last three enforcement fixes were each broken
in the act of enforcing a rule. So these test the case the guard must **pass** as carefully as the
case it must block: a checker stuck on "block" is indistinguishable from a working one if you only
ever test the blocking.
"""

from __future__ import annotations

from typing import Any

import pytest
from lightning.pytorch.callbacks import EarlyStopping, ModelCheckpoint

from admet.training.selection import (
    WarmupAwareEarlyStopping,
    WarmupAwareModelCheckpoint,
    warmup_epochs_of,
)


class _Trainer:
    """Only the attribute the guard reads."""

    def __init__(self, epoch: int) -> None:
        self.current_epoch = epoch


@pytest.fixture
def reached(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record whether the Lightning base implementation was reached."""
    calls: list[str] = []

    def _ckpt_val(self: Any, trainer: Any, module: Any) -> None:
        calls.append("checkpoint.on_validation_end")

    def _ckpt_train(self: Any, trainer: Any, module: Any) -> None:
        calls.append("checkpoint.on_train_epoch_end")

    def _stop_val(self: Any, trainer: Any, module: Any) -> None:
        calls.append("stopping.on_validation_end")

    def _stop_train(self: Any, trainer: Any, module: Any) -> None:
        calls.append("stopping.on_train_epoch_end")

    monkeypatch.setattr(ModelCheckpoint, "on_validation_end", _ckpt_val)
    monkeypatch.setattr(ModelCheckpoint, "on_train_epoch_end", _ckpt_train)
    monkeypatch.setattr(EarlyStopping, "on_validation_end", _stop_val)
    monkeypatch.setattr(EarlyStopping, "on_train_epoch_end", _stop_train)
    return calls


# ── the case it must BLOCK ───────────────────────────────────────────────────────
@pytest.mark.parametrize("epoch", [0, 1, 2, 3, 4])
def test_nothing_is_selected_from_inside_the_hold(reached: list[str], epoch: int) -> None:
    """Epochs 0-4 with a 5-epoch hold: the gate is pinned at 0.5, so no checkpoint from here is
    a gated-fusion model. 8 of 40 fusion_all runs selected exactly these epochs."""
    ckpt = WarmupAwareModelCheckpoint(warmup_epochs=5)
    stop = WarmupAwareEarlyStopping(monitor="val/loss", warmup_epochs=5)
    trainer = _Trainer(epoch)
    ckpt.on_validation_end(trainer, None)  # type: ignore[arg-type]
    ckpt.on_train_epoch_end(trainer, None)  # type: ignore[arg-type]
    stop.on_validation_end(trainer, None)  # type: ignore[arg-type]
    stop.on_train_epoch_end(trainer, None)  # type: ignore[arg-type]
    assert reached == [], f"selection reached the base implementation at epoch {epoch}"


# ── the case it must PASS (CLAUDE.md 7c) ─────────────────────────────────────────
@pytest.mark.parametrize("epoch", [5, 6, 20, 107])
def test_selection_resumes_the_moment_the_hold_ends(reached: list[str], epoch: int) -> None:
    """THE MUST-PASS CASE. A guard stuck on "block" would save no checkpoint at all, every run
    would report best_epoch -1, and every must-block test above would still pass."""
    ckpt = WarmupAwareModelCheckpoint(warmup_epochs=5)
    stop = WarmupAwareEarlyStopping(monitor="val/loss", warmup_epochs=5)
    trainer = _Trainer(epoch)
    ckpt.on_validation_end(trainer, None)  # type: ignore[arg-type]
    stop.on_validation_end(trainer, None)  # type: ignore[arg-type]
    assert reached == ["checkpoint.on_validation_end", "stopping.on_validation_end"], reached


def test_with_no_hold_they_are_the_lightning_originals(reached: list[str]) -> None:
    """Every configuration without a gate passes warmup_epochs=0, and must be unaffected --
    the fix must not quietly change the 22-endpoint DNN, GNN and LSTM baselines."""
    ckpt = WarmupAwareModelCheckpoint(warmup_epochs=0)
    stop = WarmupAwareEarlyStopping(monitor="val/loss", warmup_epochs=0)
    ckpt.on_validation_end(_Trainer(0), None)  # type: ignore[arg-type]
    stop.on_validation_end(_Trainer(0), None)  # type: ignore[arg-type]
    assert reached == ["checkpoint.on_validation_end", "stopping.on_validation_end"]


def test_both_hooks_are_guarded_not_only_one(reached: list[str]) -> None:
    """Lightning saves from either hook depending on configuration. Guarding one would
    reintroduce the bug at half strength -- a run could still select inside the hold."""
    ckpt = WarmupAwareModelCheckpoint(warmup_epochs=5)
    ckpt.on_train_epoch_end(_Trainer(2), None)  # type: ignore[arg-type]
    assert reached == []
    ckpt.on_train_epoch_end(_Trainer(9), None)  # type: ignore[arg-type]
    assert reached == ["checkpoint.on_train_epoch_end"]


# ── reading the hold off the module ──────────────────────────────────────────────
def test_a_module_without_a_gate_has_no_hold() -> None:
    class Plain:
        pass

    assert warmup_epochs_of(Plain()) == 0  # type: ignore[arg-type]


def test_the_hold_is_read_from_the_module() -> None:
    class Gated:
        gate_warmup_epochs = 5

    assert warmup_epochs_of(Gated()) == 5  # type: ignore[arg-type]


def test_a_nonsense_hold_is_treated_as_none() -> None:
    """Never raise mid-sweep over a config value; a bad value means no hold, not a crash."""

    class Odd:
        gate_warmup_epochs = "not a number"

    assert warmup_epochs_of(Odd()) == 0  # type: ignore[arg-type]


def test_a_negative_hold_is_clamped() -> None:
    class Negative:
        gate_warmup_epochs = -3

    assert warmup_epochs_of(Negative()) == 0  # type: ignore[arg-type]
