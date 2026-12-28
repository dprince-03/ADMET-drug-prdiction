"""The warmup must be driven by Lightning, not merely be callable.

`GatedFusion` holds its gate when `_epoch < gate_warmup_epochs`, and nothing sets `_epoch` except
`AdmetLitModule.on_train_epoch_start`. If Lightning never calls that hook -- a renamed hook, a
module that overrides it, a Trainer configured without a training loop -- the gate stays at the
released sentinel and the warmup silently does nothing, while every unit test above still passes.
That is precisely the failure CLAUDE.md section 7 is about, so this file runs a real
`lightning.Trainer` over a real `GatedFusion` for real epochs.
"""

from __future__ import annotations

from typing import Any

import lightning as L
import torch
from torch.utils.data import DataLoader, TensorDataset

from admet.models.fusion import GatedFusion

WARMUP = 2
EPOCHS = 4


class _ToyGatedModule(L.LightningModule):
    """The smallest thing that embeds a real `GatedFusion` and can be trained by Lightning.

    Deliberately not `AdmetLitModule`: that needs featurised graphs, a vocabulary and a fold on
    disk. What is under test is whether Lightning drives the hold, which this answers directly --
    the hook body is copied from the real module and asserted against it in
    `test_the_real_module_uses_the_same_hook`.
    """

    def __init__(self, gate_warmup_epochs: int = WARMUP) -> None:
        super().__init__()
        self.fusion = GatedFusion(
            dims={"gnn": 8, "lstm": 8},
            trunk_hidden=16,
            out_dim=8,
            gate_warmup_epochs=gate_warmup_epochs,
        )
        self.head = torch.nn.Linear(8, 1)
        self.gate_by_epoch: dict[int, float] = {}
        self.held_by_epoch: dict[int, bool] = {}

    def on_train_epoch_start(self) -> None:
        self.fusion.set_epoch(self.current_epoch)

    def training_step(self, batch: Any, _index: int) -> torch.Tensor:
        features, target = batch
        out = self.fusion({"gnn": features[:, :8], "lstm": features[:, 8:]})
        # Record what the gate actually applied this epoch, which is the question.
        self.gate_by_epoch[self.current_epoch] = float(out.gates.std())
        self.held_by_epoch[self.current_epoch] = self.fusion.gate_is_held
        return torch.nn.functional.mse_loss(self.head(out.embedding).squeeze(-1), target)

    def configure_optimizers(self) -> torch.optim.Optimizer:
        return torch.optim.Adam(self.parameters(), lr=0.1)


def _loader(batch: int = 64) -> DataLoader[Any]:
    torch.manual_seed(0)
    features = torch.randn(batch, 16)
    # A target the gate can exploit, so an unheld gate has a reason to move off 0.5.
    target = features[:, 0] * 3.0
    return DataLoader(TensorDataset(features, target), batch_size=16)


def _trainer(**kwargs: Any) -> L.Trainer:
    return L.Trainer(
        max_epochs=EPOCHS,
        accelerator="cpu",
        logger=False,
        enable_checkpointing=False,
        enable_progress_bar=False,
        enable_model_summary=False,
        **kwargs,
    )


def test_lightning_calls_the_hook_so_the_gate_is_held_then_released() -> None:
    module = _ToyGatedModule()

    _trainer().fit(module, _loader())

    assert module.held_by_epoch == {0: True, 1: True, 2: False, 3: False}, module.held_by_epoch


def test_a_held_epoch_applies_an_identical_gate_to_every_molecule() -> None:
    """Standard deviation across the batch is 0 while held, and non-zero once released."""
    module = _ToyGatedModule()

    _trainer().fit(module, _loader())

    for epoch in range(WARMUP):
        assert module.gate_by_epoch[epoch] == 0.0, f"epoch {epoch} was not held flat"
    assert module.gate_by_epoch[EPOCHS - 1] > 0.0, "the released gate never varied by molecule"


def test_a_warmup_longer_than_the_run_holds_throughout() -> None:
    module = _ToyGatedModule(gate_warmup_epochs=EPOCHS + 10)

    _trainer().fit(module, _loader())

    assert all(module.held_by_epoch.values())
    assert set(module.gate_by_epoch.values()) == {0.0}


def test_zero_warmup_is_never_held_in_a_real_loop() -> None:
    module = _ToyGatedModule(gate_warmup_epochs=0)

    _trainer().fit(module, _loader())

    assert not any(module.held_by_epoch.values())


def test_the_real_module_uses_the_same_hook() -> None:
    """The toy module copies the hook; this pins that the real one has it and that it fires.

    Without this the toy could pass while `AdmetLitModule` spelled the hook differently.
    """
    import inspect

    from admet.models.lit_module import AdmetLitModule

    # The hook must exist under the name Lightning calls, and must be the module's own rather
    # than inherited no-op from LightningModule.
    assert "on_train_epoch_start" in vars(AdmetLitModule), (
        "AdmetLitModule does not define the hook; an inherited no-op would never set the epoch"
    )
    body = inspect.getsource(AdmetLitModule.on_train_epoch_start)
    assert "set_epoch(self.current_epoch)" in body, (
        "the hook must hand the gate the TRAINER's epoch; anything else drifts from the loop"
    )

    # And the toy module's hook is the same call, so what this file proves transfers.
    assert "set_epoch(self.current_epoch)" in inspect.getsource(
        _ToyGatedModule.on_train_epoch_start
    )


def _gated_admet_module(**overrides: Any) -> Any:
    from admet.models.lit_module import build_module

    return build_module(
        dataset="dili",
        task="classification",
        metric="roc-auc",
        node_dim=9,
        edge_dim=3,
        config={
            "branches": ["gnn", "lstm"],
            "gate_enabled": True,
            "global_gate": True,
            "vocab_size": 40,
            **overrides,
        },
    )


def test_the_real_module_passes_the_warmup_through_to_the_fusion() -> None:
    module = _gated_admet_module(gate_warmup_epochs=7)

    assert module.fusion is not None
    assert module.fusion.gate_warmup_epochs == 7
