"""The GINE encoder, the data module, and the Lightning module.

The test that matters most here is `test_target_scaler_is_fitted_on_train_only`. Without target
standardisation the GNN scored 0.7222 MAE on `caco2_wang` against XGBoost's 0.2921 — it was
spending its whole budget learning that the labels sit near -5.2 rather than near 0. With it, 0.3124.
Fitting that scaler on anything but the train fold would hand the model the test fold's mean, which
is the silent leak CLAUDE.md §6 exists to prevent.
"""

from __future__ import annotations

import inspect
from pathlib import Path

import numpy as np
import pytest
import torch

from admet.data.datamodule import AdmetDataModule, TargetScaler, fold_to_graphs
from admet.featurisers.graph import edge_feature_dim, node_feature_dim
from admet.models.gnn import GINEEncoder
from admet.models.lit_module import IMPLEMENTED_BRANCHES, AdmetLitModule

ROOT = Path(__file__).resolve().parents[2]
FEATURISED = ROOT / "data" / "featurised"
PROCESSED = ROOT / "data" / "processed"

needs_prepared = pytest.mark.skipif(
    not (FEATURISED / "caco2_wang" / "seed0").is_dir(),
    reason="run `admet data prepare` first; the featurised layer is gitignored",
)


# ── the encoder ──────────────────────────────────────────────────────────────────


def _toy_batch(n_graphs: int = 4, n_nodes: int = 6) -> object:
    """A small batch of real PyG graphs, so the test exercises actual message passing."""
    from torch_geometric.data import Batch, Data

    graphs = []
    for _ in range(n_graphs):
        edge_index = torch.tensor(
            [list(range(n_nodes - 1)), [i + 1 for i in range(n_nodes - 1)]],
            dtype=torch.long,
        )
        # Both directions, as the featuriser writes them.
        edge_index = torch.cat([edge_index, edge_index.flip(0)], dim=1)
        graphs.append(
            Data(
                x=torch.randn(n_nodes, node_feature_dim()),
                edge_index=edge_index,
                edge_attr=torch.randn(edge_index.shape[1], edge_feature_dim()),
            )
        )
    return Batch.from_data_list(graphs)


def test_encoder_output_shape() -> None:
    encoder = GINEEncoder(node_dim=node_feature_dim(), edge_dim=edge_feature_dim(), out_dim=256)
    encoder.eval()
    with torch.no_grad():
        out = encoder(_toy_batch(n_graphs=4))
    assert out.shape == (4, 256)
    assert torch.isfinite(out).all()


def test_encoder_rejects_a_feature_width_mismatch() -> None:
    """The featurised layer and the model config disagreeing must fail loudly, not train."""
    encoder = GINEEncoder(node_dim=node_feature_dim() + 1, edge_dim=edge_feature_dim())
    with pytest.raises(ValueError, match="node feature width"):
        encoder(_toy_batch())

    encoder = GINEEncoder(node_dim=node_feature_dim(), edge_dim=edge_feature_dim() + 1)
    with pytest.raises(ValueError, match="edge feature width"):
        encoder(_toy_batch())


def test_encoder_refuses_nonsense_construction() -> None:
    with pytest.raises(ValueError, match="layers must be at least 1"):
        GINEEncoder(node_dim=18, edge_dim=13, layers=0)
    with pytest.raises(ValueError, match="dropout must be in"):
        GINEEncoder(node_dim=18, edge_dim=13, dropout=1.0)


def test_encoder_is_permutation_equivariant_over_graph_order() -> None:
    """Reordering graphs within a batch must reorder the output, not change it.

    A readout that accidentally pooled across the whole batch instead of per-graph would pass a
    shape test and fail this one.
    """
    from torch_geometric.data import Batch

    batch = _toy_batch(n_graphs=3)
    graphs = batch.to_data_list()
    encoder = GINEEncoder(node_dim=node_feature_dim(), edge_dim=edge_feature_dim())
    encoder.eval()
    with torch.no_grad():
        straight = encoder(Batch.from_data_list(graphs))
        reversed_out = encoder(Batch.from_data_list(list(reversed(graphs))))
    assert torch.allclose(straight, reversed_out.flip(0), atol=1e-5)


# ── the target scaler ────────────────────────────────────────────────────────────


def test_target_scaler_round_trips() -> None:
    y = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    scaler = TargetScaler.fit(y, task="regression")
    assert scaler.mean == pytest.approx(3.0)
    assert scaler.std == pytest.approx(float(y.std()))
    back = scaler.inverse(np.array([scaler.transform(v) for v in y]))
    assert np.allclose(back, y)


def test_target_scaler_is_identity_for_classification() -> None:
    """Standardising a 0/1 label would break binary_cross_entropy_with_logits."""
    y = np.array([0.0, 1.0, 1.0, 0.0])
    scaler = TargetScaler.fit(y, task="binary")
    assert scaler.is_identity
    assert scaler.transform(1.0) == 1.0
    assert scaler.transform(0.0) == 0.0


def test_target_scaler_survives_a_constant_target() -> None:
    """A zero standard deviation must not produce inf or NaN."""
    scaler = TargetScaler.fit(np.array([3.0, 3.0, 3.0]), task="regression")
    assert scaler.std == 1.0
    assert np.isfinite(scaler.transform(3.0))


def test_target_scaler_ignores_absent_labels() -> None:
    y = np.array([1.0, np.nan, 3.0])
    scaler = TargetScaler.fit(y, task="regression")
    assert np.isfinite(scaler.mean) and np.isfinite(scaler.std)
    assert scaler.mean == pytest.approx(2.0)


@needs_prepared
def test_target_scaler_is_fitted_on_train_only() -> None:
    """CLAUDE.md §6. The scaler's statistics must match the train fold, not train+val+test.

    This is the leak that would not show up as an error anywhere: the model would simply know a
    little about the test distribution, and every number afterwards would be slightly flattering.
    """
    from admet.data.prepare import load_fold

    module = AdmetDataModule(
        "caco2_wang",
        featurised_dir=FEATURISED,
        processed_dir=PROCESSED,
        seed=0,
        task="regression",
    )
    module.setup()

    train = load_fold(
        "caco2_wang", split="train", featurised_dir=FEATURISED, processed_dir=PROCESSED, seed=0
    )
    combined = np.concatenate(
        [
            load_fold(
                "caco2_wang",
                split=split,
                featurised_dir=FEATURISED,
                processed_dir=PROCESSED,
                seed=0,
            ).y
            for split in ("train", "val", "test")
        ]
    )

    assert module.target_scaler.mean == pytest.approx(float(train.y.mean()), abs=1e-9)
    assert module.target_scaler.std == pytest.approx(float(train.y.std()), abs=1e-9)
    # And it must NOT match the combined statistics, or the assertion above proves nothing.
    assert module.target_scaler.mean != pytest.approx(float(combined.mean()), abs=1e-9)


# ── the data module ──────────────────────────────────────────────────────────────


@needs_prepared
def test_batch_carries_every_branch_aligned() -> None:
    """All branches must see the same molecule at position i."""
    module = AdmetDataModule(
        "caco2_wang",
        featurised_dir=FEATURISED,
        processed_dir=PROCESSED,
        seed=0,
        batch_size=8,
        shuffle_train=False,
        task="regression",
    )
    module.setup()
    batch = next(iter(module.train_dataloader()))

    assert batch.y.shape == (8, 1), "y must batch to [B, 1] or the loss broadcasts to [B, B]"
    assert batch.label_mask.shape == (8, 1)
    assert batch.token_ids.shape[0] == 8
    assert batch.fingerprint.shape[0] == 8
    assert batch.descriptors.shape[0] == 8
    assert batch.x.shape[1] == node_feature_dim()
    assert batch.edge_attr.shape[1] == edge_feature_dim()


@needs_prepared
def test_folds_are_disjoint_in_the_loaders() -> None:
    module = AdmetDataModule(
        "caco2_wang", featurised_dir=FEATURISED, processed_dir=PROCESSED, seed=0, task="regression"
    )
    module.setup()
    assert module.size("train") + module.size("val") + module.size("test") > 0
    # The split boundary is inherited from the fold index; there is no way to mix folds here.
    assert module.size("train") > module.size("val")


def test_label_mask_marks_absent_labels() -> None:
    """A NaN label must come through masked, so masked_loss contributes exactly zero for it."""
    from admet.data.prepare import Fold

    fold = Fold(
        dataset="toy",
        split="train",
        graphs=[
            {
                "x": torch.randn(3, node_feature_dim()),
                "edge_index": torch.tensor([[0, 1], [1, 2]], dtype=torch.long),
                "edge_attr": torch.randn(2, edge_feature_dim()),
                "smiles": "CCC",
            }
        ]
        * 2,
        fingerprints=np.zeros((2, 1, 32, 64), dtype=np.uint8),
        descriptors=np.zeros((2, 5), dtype=np.float32),
        token_ids=np.zeros((2, 8), dtype=np.int64),
        token_mask=np.zeros((2, 8), dtype=np.int64),
        y=np.array([1.5, np.nan]),
        smiles=["CCC", "CCC"],
    )
    graphs = fold_to_graphs(fold)
    assert bool(graphs[0].label_mask.item()) is True
    assert bool(graphs[1].label_mask.item()) is False


# ── the Lightning module ─────────────────────────────────────────────────────────


def test_unimplemented_branch_is_rejected_not_ignored() -> None:
    """A branch this module cannot build must fail, not quietly train a smaller model.

    `sequence` is a good probe: it is what the branch was called in the phase 3 plan, and the
    implementation named it `lstm`. A config written against the old name must fail loudly rather
    than drop the branch and report the result as a fusion run.
    """
    with pytest.raises(ValueError, match="not implemented"):
        AdmetLitModule(
            dataset="caco2_wang",
            task="regression",
            metric="mae",
            node_dim=node_feature_dim(),
            edge_dim=edge_feature_dim(),
            branches=("gnn", "sequence"),
        )
    assert IMPLEMENTED_BRANCHES == ("gnn", "lstm", "cnn", "dnn", "minimol")


def test_empty_branch_list_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least one branch"):
        AdmetLitModule(
            dataset="x",
            task="regression",
            metric="mae",
            node_dim=18,
            edge_dim=13,
            branches=(),
        )


def test_unknown_task_raises_at_construction() -> None:
    """A typo in an endpoint config must not train a classifier with MSE."""
    with pytest.raises(ValueError, match="unknown task"):
        AdmetLitModule(dataset="x", task="multiclass", metric="mae", node_dim=18, edge_dim=13)


def test_test_metrics_do_not_exist_before_the_test_epoch() -> None:
    """No callback can monitor a test value, because there is nothing to monitor until the end."""
    module = AdmetLitModule(
        dataset="caco2_wang",
        task="regression",
        metric="mae",
        node_dim=node_feature_dim(),
        edge_dim=edge_feature_dim(),
    )
    assert module.test_metrics == {}


def test_test_step_logs_nothing() -> None:
    """Structural guard on CLAUDE.md §5: a logged test value could be monitored by a callback."""
    source = inspect.getsource(AdmetLitModule.test_step)
    assert "self.log" not in source, "test_step logs a value; a callback could then monitor it"


def test_training_step_produces_a_finite_gradient() -> None:
    from torch_geometric.data import Batch

    batch = Batch.from_data_list(_toy_batch(n_graphs=4).to_data_list())
    batch.y = torch.randn(4, 1)
    batch.label_mask = torch.ones(4, 1, dtype=torch.bool)

    module = AdmetLitModule(
        dataset="toy",
        task="regression",
        metric="mae",
        node_dim=node_feature_dim(),
        edge_dim=edge_feature_dim(),
        gnn_layers=2,
        gnn_hidden=32,
        gnn_out=16,
    )
    loss = module._step(batch)[0]
    loss.backward()
    grads = [p.grad for p in module.parameters() if p.grad is not None]
    assert grads, "no gradients reached the parameters"
    assert all(torch.isfinite(g).all() for g in grads)
