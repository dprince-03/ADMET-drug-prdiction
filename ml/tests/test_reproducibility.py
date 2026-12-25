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
TINY_MODEL = {
    "name": "gnn",
    "branches": ["gnn"],
    "gnn_layers": 2,
    "gnn_hidden": 32,
    "gnn_out": 32,
    "gnn_dropout": 0.1,
    "head_hidden": 16,
    "head_dropout": 0.0,
    "learning_rate": 1e-3,
    "weight_decay": 1e-5,
    "scheduler_patience": 2,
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
    """R-1. Two runs, same seed, same config -- the reported metric must match exactly.

    Exactly, not approximately. A tolerance here would pass a pipeline that reseeds somewhere it
    should not, which is precisely the failure R-1 exists to catch: the drift is small at three
    epochs and large at three hundred.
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
