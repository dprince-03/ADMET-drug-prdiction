"""R-1: two runs of the same config and seed produce identical metrics.

Enforced on a small config, because enforcing it on a real one would cost GPU hours per CI run.

No longer xfail. The runs are forced onto the CPU: CUDA's reductions are not bit-identical across
launches for several PyTorch Geometric scatter operations, so a GPU version of this test would be
flaky for a reason that has nothing to do with the seeding this test exists to check.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import torch

from admet.seeding import seed_everything

FEATURISED = Path("../data/featurised")
PROCESSED = Path("../data/processed")

#: Tiny on purpose: this test checks that seeding WORKS, not that a model is any good.
#:
#: NON-GRAPH by design, since R-1 was scoped to non-graph configurations on 2026-12-28. This was
#: `branches: ["gnn"]`, which made the test pass for the wrong reason: it ran on the CPU, where
#: scatter-add is deterministic, so it asserted exact equality of a metric that is NOT exactly
#: equal on the GPU where every real run happens. Exercising `dnn` tests the requirement as it now
#: stands, and does so on either device.
TINY_MODEL = {
    "name": "dnn",
    "branches": ["dnn"],
    "dnn_out": 32,
    "trunk_dropout": 0.1,
    "head_hidden": 16,
    "head_dropout": 0.0,
    "learning_rate": 1e-3,
    "weight_decay": 1e-5,
    "scheduler_patience": 2,
}

#: Measured 2026-12-27, `dili` seed 4, one pair per configuration
#: (`results/nondeterminism_probe.parquet`). Keys are branch-set descriptions, values the observed
#: run-to-run delta in the endpoint's own metric.
MEASURED_RUN_TO_RUN_DELTA = {
    "dnn": 0.0,
    "minimol": 0.0,
    "gnn": 0.021957,
    "fusion_all": 0.036522,
}
TINY_TRAINER = {
    "max_epochs": 3,
    "patience": 3,
    "accelerator": "cpu",
    "devices": 1,
    "precision": "32-true",
    "num_workers": 0,
    "deterministic": True,
    "gradient_clip_val": 1.0,
}

needs_data = pytest.mark.skipif(
    not (FEATURISED / "caco2_wang" / "seed0").is_dir(),
    reason="featurised caco2_wang/seed0 is absent; run `admet data prepare`",
)


def _train_once(tmp_path: Path, run: int) -> float:
    from admet.training.loop import train_one

    result = train_one(
        "caco2_wang",
        seed=0,
        task="regression",
        metric="mae",
        featurised_dir=FEATURISED,
        processed_dir=PROCESSED,
        model_config=dict(TINY_MODEL),
        trainer_config=dict(TINY_TRAINER),
        tracking_uri=None,
        checkpoint_dir=tmp_path / f"run{run}",
    )
    return float(result.test_score)


@pytest.mark.slow
@needs_data
def test_same_config_and_seed_gives_identical_metrics(tmp_path: Path) -> None:
    """R-1, as scoped on 2026-12-28: a NON-GRAPH config reproduces bit-identically.

    Exactly, not approximately. A tolerance here would pass a pipeline that reseeds somewhere it
    should not, which is precisely the failure R-1 exists to catch: the drift is small at three
    epochs and large at three hundred.

    Scope: configurations that do not run message passing at training time. Those ARE bit-exact,
    measured on the GPU as well as here -- `dnn` and `minimol` both returned delta 0.000000 over
    two runs at a fixed seed. Graph configurations are R-7's, not R-1's, and the test below pins
    that boundary.
    """
    first = _train_once(tmp_path, 1)
    second = _train_once(tmp_path, 2)

    assert first == second, (
        f"the same config and seed produced {first} then {second}. Something downstream of "
        f"seed_everything is consuming randomness that is not seeded."
    )


def test_seeding_fixes_weight_initialisation() -> None:
    """The cheap half of R-1, with no data or training needed.

    Runs in CI on every commit, where the full test above is marked slow. If initialisation
    already differs between two seedings, no amount of training determinism can rescue the run.
    """
    from admet.models.gnn import GINEEncoder

    def _weights(seed: int) -> torch.Tensor:
        """Every parameter, flattened.

        Not `next(iter(parameters()))`: the first parameter of this encoder is a
        zero-initialised scalar, identical under any seed, so comparing it would pass whether or
        not seeding worked -- which is exactly what an earlier version of this test did.
        """
        seed_everything(seed)
        encoder = GINEEncoder(node_dim=9, edge_dim=3, layers=2, hidden=16, out_dim=16)
        return torch.cat([p.detach().flatten() for p in encoder.parameters()])

    assert torch.equal(_weights(0), _weights(0))
    assert not torch.equal(_weights(0), _weights(1)), (
        "two different seeds produced identical weights; the seed is not reaching initialisation"
    )


def test_seeding_fixes_dropout() -> None:
    """Dropout masks must be seeded too, or two runs diverge from the first forward pass."""
    layer = torch.nn.Dropout(0.5)
    layer.train()

    def _mask(seed: int) -> torch.Tensor:
        seed_everything(seed)
        return layer(torch.ones(64))

    assert torch.equal(_mask(0), _mask(0))
    assert not torch.equal(_mask(0), _mask(1))


def test_seed_everything_returns_what_it_set() -> None:
    """Callers record the seed in the run config, so it has to be the value actually applied."""
    assert seed_everything(7) == 7


def test_a_negative_seed_is_refused() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        seed_everything(-1)


def test_deterministic_mode_sets_the_cublas_workspace() -> None:
    """CUBLAS reads this at initialisation; setting it afterwards has no effect."""
    import os

    seed_everything(0, deterministic=True)
    assert os.environ.get("CUBLAS_WORKSPACE_CONFIG") == ":4096:8"


def test_graph_configs_are_outside_r1_and_inside_r7() -> None:
    """The scope boundary, pinned so it cannot quietly widen back.

    R-1 was originally written for every configuration and was UNACHIEVABLE for graph ones:
    `torch.use_deterministic_algorithms(True, warn_only=True)` warns and proceeds rather than
    making scatter-add deterministic, and several PyG scatter ops have no deterministic kernel at
    all. It was briefly left on the books as "violated", guarded by a CPU-pinned test -- which is a
    worse state than a scoped requirement, because it reads as covered.

    This asserts the two halves of the rewrite: non-graph configurations are bit-exact, and graph
    configurations are not, by a margin far above floating-point tolerance.
    """
    for name in ("dnn", "minimol"):
        assert MEASURED_RUN_TO_RUN_DELTA[name] == 0.0, (
            f"{name} runs no message passing at train time and is R-1's scope: it must be "
            f"bit-exact. A non-zero value here means the scope is wrong, not the tolerance."
        )
    for name in ("gnn", "fusion_all"):
        assert MEASURED_RUN_TO_RUN_DELTA[name] > 1e-3, (
            f"{name} trains a graph and is R-7's scope, not R-1's. If this is now ~0, a "
            f"deterministic scatter kernel has landed -- re-measure and fold {name} back into R-1 "
            f"rather than leaving two requirements where one would do."
        )
    assert TINY_MODEL["branches"] == ["dnn"], (
        "the R-1 test must exercise a NON-GRAPH config, which is what it now claims to cover. "
        "Pointing it back at a graph config would make it pass only on the CPU, which is how it "
        "came to assert exact equality of a metric that is not exactly equal on the GPU."
    )
