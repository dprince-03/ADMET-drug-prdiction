"""The gate's parameterisation, reworked on 2026-12-26 after it was measured collapsing.

Over 30 `gnn_lstm` runs the original `sigmoid(Linear(...))` gate produced values at 0.0 or 1.0 and
almost nowhere between, with a different branch winning per seed (sd ~0.55 across the five seeds
of one endpoint). These tests pin the three properties that are meant to prevent that, and the
summary function that stops a bimodal distribution being reported as its mean.
"""

from __future__ import annotations

import math
from typing import Any

import pytest
import torch

from admet.models.fusion import MAX_ENTROPY, GatedFusion, summarise_gates

DIMS = {"gnn": 8, "lstm": 8}


def _fusion(**kwargs: object) -> GatedFusion:
    defaults: dict[str, object] = {"dims": DIMS, "trunk_hidden": 16, "out_dim": 8}
    return GatedFusion(**{**defaults, **kwargs})  # type: ignore[arg-type]


def _features(batch: int = 32) -> dict[str, torch.Tensor]:
    torch.manual_seed(0)
    return {name: torch.randn(batch, dim) for name, dim in DIMS.items()}


# ── 1. zero initialisation ────────────────────────────────────────────────────────
def test_every_gate_starts_at_one_half() -> None:
    """No path begins advantaged, and the sigmoid gradient starts at its maximum."""
    fusion = _fusion(branch_dropout=0.0)
    fusion.eval()
    output = fusion(_features())
    assert torch.allclose(output.gates, torch.full_like(output.gates, 0.5))
    assert torch.allclose(output.global_gates, torch.full_like(output.global_gates, 0.5))


def test_zero_init_still_learns_a_different_weight_per_path() -> None:
    """The claim that zeroing the gate weight does not freeze it.

    Each gate row scales a different slice of the input, so the rows receive different gradients
    from the first backward pass. If this ever fails, the zero init IS freezing the gate and the
    docstring in models/fusion.py is wrong.
    """
    fusion = _fusion(branch_dropout=0.0)
    output = fusion(_features())
    output.embedding.sum().backward()

    assert fusion.gate.weight.grad is not None
    assert fusion.gate.weight.grad.abs().sum() > 0, "the zero-initialised gate got no gradient"
    rows = fusion.gate.weight.grad
    assert not torch.allclose(rows[0], rows[1]), "both gate rows got the same gradient"


# ── 2. entropy regularisation ─────────────────────────────────────────────────────
def test_penalty_is_zero_when_gates_sit_at_one_half() -> None:
    fusion = _fusion(branch_dropout=0.0)
    fusion.eval()
    assert float(fusion(_features()).entropy_penalty.detach()) == pytest.approx(0.0, abs=1e-6)


def test_penalty_approaches_log_two_when_gates_saturate() -> None:
    """A saturated gate is maximally penalised; a clamp keeps it finite rather than infinite."""
    fusion = _fusion(branch_dropout=0.0)
    with torch.no_grad():
        fusion.gate.bias.fill_(40.0)  # sigmoid(40) is 1.0 to floating-point precision
    fusion.eval()
    penalty = float(fusion(_features()).entropy_penalty.detach())
    assert penalty == pytest.approx(MAX_ENTROPY, abs=1e-3)
    assert math.isfinite(penalty)


def test_entropy_gradient_vanishes_at_full_saturation() -> None:
    """A documented LIMITATION, pinned so nobody later assumes entropy alone is enough.

    `dH/dz = -z * g(1-g)`, and `g(1-g)` is about 2e-9 at `z = 20` -- below float32 resolution.
    The entropy term can prevent a collapse; it cannot reverse one. That is why zero
    initialisation and branch dropout exist, and why `logit_penalty` exists beside it.
    """
    fusion = _fusion(branch_dropout=0.0)
    with torch.no_grad():
        fusion.gate.bias.fill_(20.0)
    fusion(_features()).entropy_penalty.backward()
    assert fusion.gate.bias.grad is not None
    assert float(fusion.gate.bias.grad.abs().sum()) == pytest.approx(0.0, abs=1e-6)


def test_logit_penalty_still_pulls_a_saturated_gate_back() -> None:
    """The restoring force that survives where the entropy term dies.

    Gradient `2z`, so it grows with saturation rather than vanishing, and it points back towards
    zero -- a positive logit gets a positive gradient, which gradient DESCENT then subtracts.
    """
    fusion = _fusion(branch_dropout=0.0)
    with torch.no_grad():
        fusion.gate.bias.fill_(20.0)
    fusion(_features()).logit_penalty.backward()

    assert fusion.gate.bias.grad is not None
    assert float(fusion.gate.bias.grad.abs().sum()) > 1.0, "no restoring force at saturation"
    assert bool((fusion.gate.bias.grad > 0).all()), "the force does not point back towards zero"


def test_the_two_penalties_disagree_about_saturation_by_design() -> None:
    """Sanity: at saturation the entropy term is maximal but flat, the logit term is steep."""
    fusion = _fusion(branch_dropout=0.0)
    with torch.no_grad():
        fusion.gate.bias.fill_(20.0)
    fusion.eval()
    output = fusion(_features())
    assert float(output.entropy_penalty.detach()) == pytest.approx(MAX_ENTROPY, abs=1e-3)
    assert float(output.logit_penalty.detach()) > 100.0


# ── 3. branch dropout ─────────────────────────────────────────────────────────────
def test_branch_dropout_never_drops_every_path() -> None:
    """A molecule with every path dropped would hand the trunk a zero vector."""
    fusion = _fusion(branch_dropout=0.9)
    fusion.train()
    torch.manual_seed(7)
    features = {name: torch.ones(512, dim) for name, dim in DIMS.items()}
    for _ in range(8):
        embedding = fusion(features).embedding
        assert embedding.shape == (512, 8)
    # Reach into the mask directly: with p=0.9 and two paths, ~81% of rows would otherwise be empty.
    mask = fusion._keep_mask(4096, torch.device("cpu"))
    assert int(mask.sum(dim=1).min()) >= 1, "some molecule had every path dropped"


def test_branch_dropout_is_training_only() -> None:
    """Evaluation must be deterministic: a dropped branch at test time is a different model."""
    fusion = _fusion(branch_dropout=0.5)
    fusion.eval()
    features = _features()
    first = fusion(features).embedding
    second = fusion(features).embedding
    assert torch.allclose(first, second)


def test_branch_dropout_does_not_distort_the_reported_gates() -> None:
    """The recorded gates are the gate's decision, not the dropout mask's."""
    fusion = _fusion(branch_dropout=0.9)
    fusion.train()
    gates = fusion(_features()).gates
    assert torch.allclose(gates, torch.full_like(gates, 0.5)), (
        "dropout leaked into the reported gate values"
    )


def test_branch_dropout_rejects_a_probability_of_one() -> None:
    with pytest.raises(ValueError, match="branch_dropout"):
        _fusion(branch_dropout=1.0)


# ── 4. the global, per-endpoint gate ──────────────────────────────────────────────
def test_global_gate_is_learned_and_input_independent() -> None:
    fusion = _fusion(branch_dropout=0.0)
    assert fusion.global_gate_logits.requires_grad
    assert fusion.global_gate_logits.shape == (len(DIMS),)

    output = fusion(_features())
    output.embedding.sum().backward()
    assert fusion.global_gate_logits.grad is not None
    assert fusion.global_gate_logits.grad.abs().sum() > 0

    # Input-independent: two different batches must give the same global gates.
    fusion.eval()
    a = fusion({name: torch.randn(4, dim) for name, dim in DIMS.items()}).global_gates
    b = fusion({name: torch.randn(9, dim) * 50 for name, dim in DIMS.items()}).global_gates
    assert torch.allclose(a, b)


def test_global_gate_can_be_switched_off() -> None:
    fusion = _fusion(branch_dropout=0.0, global_gate=False)
    fusion.eval()
    gates = fusion(_features()).global_gates
    assert torch.allclose(gates, torch.ones_like(gates))


def test_gate_names_and_global_names_line_up() -> None:
    fusion = _fusion()
    assert fusion.gate_names() == ("gate_gnn", "gate_lstm")
    assert fusion.global_gate_names() == ("global_gate_gnn", "global_gate_lstm")


# ── 5. the ungated ablation still behaves ─────────────────────────────────────────
def test_ungated_reports_ones_and_no_penalty() -> None:
    fusion = _fusion(gate_enabled=False)
    fusion.train()
    output = fusion(_features())
    assert torch.allclose(output.gates, torch.ones_like(output.gates))
    assert torch.allclose(output.global_gates, torch.ones_like(output.global_gates))
    assert float(output.entropy_penalty) == 0.0
    assert float(output.logit_penalty) == 0.0


# ── 6. the summary refuses to hide bimodality ─────────────────────────────────────
def test_a_bimodal_gate_is_not_summarised_as_its_mean() -> None:
    """The reason this function exists.

    Half the molecules at 0 and half at 1 averages to 0.5, which reads as "mildly useful" and
    describes none of them. `_saturation` near 1.0 is the flag that says the mean is unreadable.
    """
    column = torch.cat([torch.zeros(500), torch.ones(500)]).unsqueeze(1)
    summary = summarise_gates(column, ["gate_gnn"])

    assert summary["gate_gnn"] == pytest.approx(0.5)
    assert summary["gate_gnn_saturation"] == pytest.approx(1.0)
    assert summary["gate_gnn_frac_shut"] == pytest.approx(0.5)
    assert summary["gate_gnn_frac_open"] == pytest.approx(0.5)
    assert summary["gate_gnn_p10"] == pytest.approx(0.0)
    assert summary["gate_gnn_p90"] == pytest.approx(1.0)


def test_a_genuinely_intermediate_gate_reports_low_saturation() -> None:
    """The contrast case: the same mean, but a mean that may actually be read."""
    column = torch.full((1000, 1), 0.5)
    summary = summarise_gates(column, ["gate_gnn"])
    assert summary["gate_gnn"] == pytest.approx(0.5)
    assert summary["gate_gnn_saturation"] == pytest.approx(0.0)


def test_summary_carries_the_global_gates() -> None:
    summary = summarise_gates(
        torch.rand(10, 2),
        ["gate_gnn", "gate_lstm"],
        global_gates=torch.tensor([0.25, 0.75]),
        global_names=["global_gate_gnn", "global_gate_lstm"],
    )
    assert summary["global_gate_gnn"] == pytest.approx(0.25)
    assert summary["global_gate_lstm"] == pytest.approx(0.75)


def test_summary_rejects_a_name_count_mismatch() -> None:
    with pytest.raises(ValueError, match="names"):
        summarise_gates(torch.rand(4, 3), ["gate_gnn"])


def test_summary_rejects_the_wrong_shape() -> None:
    with pytest.raises(ValueError, match="n_paths"):
        summarise_gates(torch.rand(4), ["gate_gnn"])


# ── the gate's own parameter group (added 2026-12-26) ────────────────────────────
def _gated_module(**overrides: Any) -> Any:
    from admet.models.lit_module import build_module

    config = {
        "branches": ["gnn", "lstm"],
        "gate_enabled": True,
        "global_gate": True,
        "vocab_size": 40,
        **overrides,
    }
    return build_module(
        dataset="dili",
        task="classification",
        metric="roc-auc",
        node_dim=9,
        edge_dim=3,
        config=config,
    )


def test_gate_parameter_names_all_resolve_to_real_parameters() -> None:
    """A name that does not exist would silently leave the gate in the trunk's group."""
    module = _gated_module()
    existing = set(dict(module.named_parameters()))
    for name in module.fusion.gate_parameter_names():
        assert f"fusion.{name}" in existing, f"{name} names no parameter"


def test_an_ungated_run_gets_exactly_one_group() -> None:
    """So a configuration with no gate is unchanged by this feature."""
    module = _gated_module(gate_enabled=False)
    groups = module._parameter_groups()
    assert len(groups) == 1
    assert len(groups[0]["params"]) == len(list(module.parameters()))


def test_the_gate_trains_at_the_configured_multiple_of_the_base_rate() -> None:
    module = _gated_module(learning_rate=1e-3, gate_lr_scale=10.0)
    trunk, gate = module._parameter_groups()
    assert trunk["lr"] == pytest.approx(1e-3)
    assert gate["lr"] == pytest.approx(1e-2)
    assert len(gate["params"]) == 3  # gate.weight, gate.bias, global_gate_logits


def test_weight_decay_is_zero_on_the_gate_whatever_the_trunk_uses() -> None:
    """Decay on a logit is a prior of sigmoid(0) = 0.5, not mild regularisation.

    It pulls toward exactly the flat "all branches equal" reading the gate exists to test, so it
    must stay off even when the trunk is decayed.
    """
    module = _gated_module(weight_decay=0.01)
    trunk, gate = module._parameter_groups()
    assert trunk["weight_decay"] == pytest.approx(0.01)
    assert gate["weight_decay"] == 0.0


def test_every_parameter_lands_in_exactly_one_group() -> None:
    """A dropped tensor would simply never train, with no error anywhere."""
    module = _gated_module()
    groups = module._parameter_groups()
    grouped = [p for g in groups for p in g["params"]]
    assert len(grouped) == len(list(module.parameters()))
    assert len({id(p) for p in grouped}) == len(grouped), "a parameter is in two groups"


def test_the_higher_rate_actually_moves_the_global_gate_off_a_half() -> None:
    """The end-to-end point, not just the plumbing.

    The global gate is `len(paths)` scalars for the whole dataset, so it receives one gradient per
    batch rather than one per weight per batch. This asserts that under the configured scale a
    handful of steps visibly moves it, because a global gate still at 0.500 after training is
    what produced a heatmap reading "all branches equal" when nothing had trained.
    """
    torch.manual_seed(0)
    module = _gated_module(learning_rate=1e-3, gate_lr_scale=10.0)
    optimiser = torch.optim.AdamW(module._parameter_groups(), lr=1e-3)

    start = torch.sigmoid(module.fusion.global_gate_logits.detach().clone())
    assert torch.allclose(start, torch.full_like(start, 0.5)), "should start at a half"

    for _ in range(10):
        optimiser.zero_grad()
        # A gradient straight onto the gate logits: this test is about the optimiser's step
        # size, not about whether a forward pass produces a useful signal.
        loss = (module.fusion.global_gate_logits - torch.tensor([3.0, -3.0])).pow(2).sum()
        loss.backward()
        optimiser.step()

    moved = torch.sigmoid(module.fusion.global_gate_logits.detach())
    assert (moved - 0.5).abs().max() > 0.01, f"global gate barely moved: {moved.tolist()}"
    assert moved[0] > 0.5 > moved[1], "the two paths should move in opposite directions"


# ── Load balancing: the batch mean, not the molecule (2026-12-27) ─────────────────────────────
#
# The 26 tests above all passed under BOTH entropy formulations, which is why the wrong one
# survived review. `log 2 - mean_i H(g_i)` is maximised when every molecule sits at 0.5, so
# raising its weight flattens per-molecule routing. `log 2 - H(mean_i g_i)` constrains only the
# average. The tests below are the ones that can tell them apart: they turn on a batch in which
# every individual gate is saturated while the batch mean sits at one half.


def _gate_driven_by_first_feature(fusion: GatedFusion, magnitude: float = 10.0) -> None:
    """Wire the gate so its output is decided by feature 0, to build a controlled split batch."""
    with torch.no_grad():
        fusion.gate.weight.zero_()
        fusion.gate.weight[:, 0] = magnitude
        fusion.gate.bias.zero_()


def _split_batch(batch: int = 32) -> dict[str, torch.Tensor]:
    """Half the molecules drive the gate hard open, half hard shut. Batch mean: one half."""
    features = _features(batch)
    for tensor in features.values():
        tensor.zero_()
    sign = torch.cat([torch.ones(batch // 2), -torch.ones(batch - batch // 2)])
    features["gnn"][:, 0] = sign
    return features


def test_a_split_batch_is_not_penalised_though_every_molecule_is_saturated() -> None:
    """THE discriminating test. Per-sample entropy would score this at the maximum, log 2."""
    fusion = _fusion()
    _gate_driven_by_first_feature(fusion)

    out = fusion(_split_batch())

    assert out.gates.min() < 0.001, "half the batch should be hard shut"
    assert out.gates.max() > 0.999, "half the batch should be hard open"
    assert out.gates.mean(dim=0).allclose(torch.tensor(0.5), atol=0.01)
    assert float(out.entropy_penalty) < 0.01, (
        f"a balanced batch of sharply routed molecules must not be penalised, "
        f"got {float(out.entropy_penalty):.4f}; under per-sample entropy this would be ~{MAX_ENTROPY:.3f}"
    )


def test_a_batch_that_leans_one_way_is_penalised() -> None:
    """The complement: same sharpness, unbalanced mean, real penalty."""
    fusion = _fusion()
    _gate_driven_by_first_feature(fusion)
    features = _split_batch()
    features["gnn"][:, 0] = 1.0  # every molecule drives the gate open

    out = fusion(features)

    assert out.gates.mean() > 0.99
    assert float(out.entropy_penalty) > 0.6, (
        f"a batch using one setting for every molecule is a collapse, "
        f"got {float(out.entropy_penalty):.4f}"
    )


def test_the_entropy_gradient_reaches_a_sharp_molecule_only_through_the_batch_mean() -> None:
    """At a batch mean of 0.5, dH/dp is exactly 0, so no individual molecule is pushed anywhere."""
    fusion = _fusion()
    _gate_driven_by_first_feature(fusion)

    fusion(_split_batch()).entropy_penalty.backward()
    balanced = fusion.gate.weight.grad.abs().max().item()

    fusion.zero_grad()
    features = _split_batch()
    features["gnn"][:, 0] = 1.0
    fusion(features).entropy_penalty.backward()
    leaning = fusion.gate.weight.grad.abs().max().item()

    assert balanced < 1e-5, f"a balanced batch should exert no entropy gradient, got {balanced:.2e}"
    assert leaning > balanced, "an unbalanced batch must be pushed back towards balance"


def test_the_entropy_weight_was_not_raised_to_compensate() -> None:
    """Pinned: the form was wrong, not the strength. A raised weight would flatten routing."""
    from pathlib import Path

    import yaml

    for name in ("cnn", "fusion_all", "gnn_cnn", "gnn_lstm"):
        config = yaml.safe_load(Path(f"configs/model/{name}.yaml").read_text())
        assert config["gate_entropy_weight"] == 0.01, name


# ── Warmup: hold at one half, then release ────────────────────────────────────────────────────


def test_the_warmup_holds_every_gate_at_one_half() -> None:
    fusion = _fusion(gate_warmup_epochs=5)
    _gate_driven_by_first_feature(fusion)
    fusion.set_epoch(0)

    out = fusion(_split_batch())

    assert fusion.gate_is_held
    assert out.gates.allclose(torch.full_like(out.gates, 0.5)), (
        "a held gate must apply 0.5 to every molecule, whatever the gate network computed"
    )
    assert out.global_gates.allclose(torch.full_like(out.global_gates, 0.5))


def test_the_warmup_releases_after_the_configured_epochs() -> None:
    fusion = _fusion(gate_warmup_epochs=5)
    _gate_driven_by_first_feature(fusion)

    fusion.set_epoch(4)
    held = fusion(_split_batch()).gates
    fusion.set_epoch(5)
    released = fusion(_split_batch()).gates

    assert held.allclose(torch.full_like(held, 0.5))
    assert released.min() < 0.001 and released.max() > 0.999, (
        "once released, the gate must route per molecule again"
    )


def test_the_gate_network_still_receives_gradient_while_held() -> None:
    """The hold removes the gate from the PREDICTION, not from the penalties.

    Without this the gate would be released from wherever its initialisation left it. With it,
    the penalties drive the logits towards zero during the hold, so release starts from 0.5.
    """
    fusion = _fusion(gate_warmup_epochs=5)
    _gate_driven_by_first_feature(fusion)
    fusion.set_epoch(0)

    out = fusion(_split_batch())
    (out.entropy_penalty + out.logit_penalty).backward()

    assert fusion.gate.weight.grad is not None
    assert fusion.gate.weight.grad.abs().sum() > 0.0, "the gate must keep training during the hold"


def test_a_held_gate_does_not_leak_the_computed_value_into_the_record() -> None:
    """A recorded gate must be the gate that shaped the prediction, not one that was discarded."""
    fusion = _fusion(gate_warmup_epochs=5)
    _gate_driven_by_first_feature(fusion)
    fusion.set_epoch(0)

    out = fusion(_split_batch())
    summary = summarise_gates(
        out.gates, [f"gate_{path}" for path in fusion.active], global_gates=out.global_gates
    )

    for path in fusion.active:
        assert summary[f"gate_{path}"] == pytest.approx(0.5)
        assert summary[f"gate_{path}_saturation"] == pytest.approx(0.0)


def test_a_module_that_never_trained_is_not_held_at_half() -> None:
    """A checkpoint reloaded for a test pass has no epoch set.

    Defaulting `_epoch` to 0 would hold such a module's gate at 0.5 and report a half-weighted
    model as the trained one -- a silent, plausible-looking wrong number.
    """
    fusion = _fusion(gate_warmup_epochs=5)
    _gate_driven_by_first_feature(fusion)

    assert not fusion.gate_is_held, "a module with no epoch set must be released, not held"
    assert fusion(_split_batch()).gates.max() > 0.999


def test_warmup_of_zero_never_holds() -> None:
    fusion = _fusion(gate_warmup_epochs=0)
    fusion.set_epoch(0)
    assert not fusion.gate_is_held


def test_warmup_rejects_a_negative_epoch_count() -> None:
    with pytest.raises(ValueError, match="gate_warmup_epochs"):
        _fusion(gate_warmup_epochs=-1)
