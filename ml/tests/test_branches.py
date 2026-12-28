"""Phase 4: the sequence branch, the image branch, the descriptor path and gated fusion."""

from __future__ import annotations

import numpy as np
import pytest
import torch

from admet.featurisers.image import featurise_image, featurise_images, image_shape
from admet.models.cnn import DescriptorEncoder, FingerprintMLP, ImageEncoder
from admet.models.fusion import PATHS, GatedFusion
from admet.models.lit_module import BRANCH_PATHS, IMPLEMENTED_BRANCHES, AdmetLitModule
from admet.models.sequence import SequenceEncoder

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
CAFFEINE = "Cn1c(=O)c2c(ncn2C)n(C)c1=O"


# ---------------------------------------------------------------- sequence branch


def test_sequence_encoder_output_shape() -> None:
    encoder = SequenceEncoder(vocab_size=40, out_dim=256)
    ids = torch.randint(1, 40, (6, 128))
    mask = torch.ones(6, 128, dtype=torch.long)
    assert encoder(ids, mask).shape == (6, 256)


def test_sequence_encoder_ignores_padding() -> None:
    """A molecule's embedding must not depend on how much padding follows it.

    This is the whole reason the branch packs its input. Reading the final hidden state at a fixed
    position instead would return the state after a run of <pad> symbols -- identical for every
    short molecule, and a near-invisible way to destroy the branch while it still trains.
    """
    encoder = SequenceEncoder(vocab_size=40, out_dim=32)
    encoder.eval()

    tokens = torch.randint(1, 40, (1, 20))

    short_ids = torch.zeros(1, 40, dtype=torch.long)
    short_ids[:, :20] = tokens
    short_mask = torch.zeros(1, 40, dtype=torch.long)
    short_mask[:, :20] = 1

    long_ids = torch.zeros(1, 128, dtype=torch.long)
    long_ids[:, :20] = tokens
    long_mask = torch.zeros(1, 128, dtype=torch.long)
    long_mask[:, :20] = 1

    with torch.no_grad():
        assert torch.allclose(
            encoder(short_ids, short_mask), encoder(long_ids, long_mask), atol=1e-6
        )


def test_sequence_encoder_batches_independently() -> None:
    """One molecule's embedding must not change because of its neighbours in the batch."""
    encoder = SequenceEncoder(vocab_size=40, out_dim=32)
    encoder.eval()

    first = torch.randint(1, 40, (1, 12))
    ids = torch.zeros(2, 64, dtype=torch.long)
    mask = torch.zeros(2, 64, dtype=torch.long)
    ids[0, :12] = first
    mask[0, :12] = 1
    ids[1, :50] = torch.randint(1, 40, (50,))
    mask[1, :50] = 1

    alone_ids = torch.zeros(1, 64, dtype=torch.long)
    alone_mask = torch.zeros(1, 64, dtype=torch.long)
    alone_ids[0, :12] = first
    alone_mask[0, :12] = 1

    with torch.no_grad():
        assert torch.allclose(encoder(ids, mask)[0], encoder(alone_ids, alone_mask)[0], atol=1e-6)


def test_sequence_encoder_pad_embedding_stays_zero() -> None:
    encoder = SequenceEncoder(vocab_size=40)
    assert torch.count_nonzero(encoder.embedding.weight[0]).item() == 0


def test_sequence_encoder_refuses_mismatched_mask() -> None:
    encoder = SequenceEncoder(vocab_size=40)
    with pytest.raises(ValueError, match="same shape"):
        encoder(torch.randint(1, 40, (2, 128)), torch.ones(2, 64, dtype=torch.long))


def test_sequence_encoder_survives_an_all_masked_row() -> None:
    """Should not happen -- every row carries <bos> -- but must not abort a 1,320-run sweep."""
    encoder = SequenceEncoder(vocab_size=40, out_dim=16)
    ids = torch.zeros(2, 32, dtype=torch.long)
    mask = torch.zeros(2, 32, dtype=torch.long)
    mask[0, :5] = 1
    assert encoder(ids, mask).shape == (2, 16)


@pytest.mark.parametrize("bad", [{"vocab_size": 0}, {"layers": 0}, {"dropout": 1.0}])
def test_sequence_encoder_refuses_nonsense(bad: dict[str, object]) -> None:
    kwargs: dict[str, object] = {"vocab_size": 40}
    kwargs.update(bad)
    with pytest.raises(ValueError):
        SequenceEncoder(**kwargs)  # type: ignore[arg-type]


# ---------------------------------------------------------------- image featuriser


def test_rendered_image_shape_and_dtype() -> None:
    image = featurise_image(ASPIRIN)
    assert image.shape == (1, 224, 224)
    assert image.dtype == np.uint8


def test_rendered_image_is_not_blank() -> None:
    """A renderer that silently produced white would train on nothing and never raise."""
    assert int((featurise_image(ASPIRIN) < 250).sum()) > 100


def test_rendering_is_deterministic() -> None:
    """Required by R-1. Coordinates are seeded; without that, re-featurising changes the input."""
    assert np.array_equal(featurise_image(ASPIRIN), featurise_image(ASPIRIN))


def test_different_molecules_render_differently() -> None:
    assert not np.array_equal(featurise_image(ASPIRIN), featurise_image(CAFFEINE))


def test_rendering_refuses_an_unparseable_molecule() -> None:
    with pytest.raises(ValueError, match="could not parse"):
        featurise_image("not-a-molecule")


def test_rendering_refuses_an_atomless_molecule() -> None:
    """`MolFromSmiles("")` returns a valid atom-less mol rather than None."""
    with pytest.raises(ValueError, match="atom-less"):
        featurise_image("")


def test_rendering_a_batch_stacks_correctly() -> None:
    batch = featurise_images([ASPIRIN, CAFFEINE])
    assert batch.shape == (2, 1, 224, 224)
    assert np.array_equal(batch[0], featurise_image(ASPIRIN))


def test_rendering_an_empty_list_returns_an_empty_array() -> None:
    assert featurise_images([]).shape == (0, 1, 224, 224)


def test_image_shape_follows_config() -> None:
    assert image_shape(None) == (1, 224, 224)
    assert image_shape({"image_size": 96}) == (1, 96, 96)


# ---------------------------------------------------------------- image / descriptor encoders


def test_image_encoder_output_shape() -> None:
    encoder = ImageEncoder(out_dim=128)
    images = torch.randint(0, 255, (4, 1, 224, 224), dtype=torch.uint8)
    assert encoder(images).shape == (4, 128)


def test_image_encoder_accepts_uint8_and_scales_it() -> None:
    """uint8 on disk is a quarter the size of float32; the encoder is where it becomes [0, 1]."""
    encoder = ImageEncoder(out_dim=8)
    encoder.eval()
    raw = torch.full((2, 1, 32, 32), 255, dtype=torch.uint8)
    scaled = torch.ones(2, 1, 32, 32)
    with torch.no_grad():
        assert torch.allclose(encoder(raw), encoder(scaled), atol=1e-6)


def test_image_encoder_is_resolution_independent() -> None:
    """Global average pooling, not a flatten, so changing image_size needs no new Linear."""
    encoder = ImageEncoder(out_dim=16)
    assert encoder(torch.zeros(2, 1, 224, 224)).shape == (2, 16)
    assert encoder(torch.zeros(2, 1, 96, 96)).shape == (2, 16)


def test_image_encoder_refuses_wrong_channel_count() -> None:
    encoder = ImageEncoder(in_channels=1)
    with pytest.raises(ValueError, match="channel"):
        encoder(torch.zeros(2, 3, 64, 64))


def test_descriptor_encoder_output_shape() -> None:
    assert DescriptorEncoder(in_dim=197, out_dim=64)(torch.randn(4, 197)).shape == (4, 64)


def test_descriptor_encoder_refuses_a_width_mismatch() -> None:
    """The featurised layer drops non-finite and constant columns, so the width varies by endpoint."""
    with pytest.raises(ValueError, match="expected 197 features"):
        DescriptorEncoder(in_dim=197)(torch.randn(4, 200))


def test_fingerprint_mlp_output_shape() -> None:
    assert FingerprintMLP(in_dim=2245, out_dim=256)(torch.randn(4, 2245)).shape == (4, 256)


# ---------------------------------------------------------------- fusion


def test_fusion_concatenates_to_704() -> None:
    """05-MODELS §5: 256 + 256 + 128 + 64."""
    assert GatedFusion().total_dim == 704


def test_fusion_emits_one_gate_per_path() -> None:
    fusion = GatedFusion()
    out = fusion(
        {
            "gnn": torch.randn(5, 256),
            "lstm": torch.randn(5, 256),
            "cnn": torch.randn(5, 128),
            "descriptors": torch.randn(5, 64),
        }
    )
    assert out.embedding.shape == (5, 256)
    assert out.gates.shape == (5, 4)
    assert fusion.gate_names() == ("gate_gnn", "gate_lstm", "gate_cnn", "gate_descriptors")


def test_gates_are_probabilities_not_a_distribution() -> None:
    """Sigmoid, not softmax: paths must not be forced to compete for a fixed budget.

    An endpoint that genuinely needs two views should be able to open both gates, and one that
    needs none should be able to close them all. Softmax would make each impossible.
    """
    fusion = GatedFusion()
    gates = fusion(
        {
            "gnn": torch.randn(7, 256),
            "lstm": torch.randn(7, 256),
            "cnn": torch.randn(7, 128),
            "descriptors": torch.randn(7, 64),
        }
    ).gates
    assert bool((gates >= 0).all() and (gates <= 1).all())
    assert not torch.allclose(gates.sum(dim=1), torch.ones(7), atol=1e-3)


def test_path_order_is_canonical_regardless_of_config_order() -> None:
    """The gate column index is written to gates.parquet; reordering would relabel the heatmap."""
    fusion = GatedFusion(dims={"descriptors": 64, "gnn": 256})
    assert fusion.active == ("gnn", "descriptors")
    # `minimol` sits beside `gnn`: it is the graph view supplied by third-party weights
    # (ADR-0014), so a configuration carries one or the other, never both.
    assert PATHS == ("gnn", "minimol", "lstm", "cnn", "descriptors")


def test_fusion_refuses_an_unknown_path() -> None:
    with pytest.raises(ValueError, match="unknown fusion path"):
        GatedFusion(dims={"transformer": 256})


def test_fusion_refuses_a_missing_input() -> None:
    fusion = GatedFusion(dims={"gnn": 256, "lstm": 256})
    with pytest.raises(ValueError, match="missing input"):
        fusion({"gnn": torch.randn(2, 256)})


def test_fusion_refuses_a_width_mismatch() -> None:
    fusion = GatedFusion(dims={"gnn": 256})
    with pytest.raises(ValueError, match="produced 128 features"):
        fusion({"gnn": torch.randn(2, 128)})


def test_ungated_fusion_reports_all_ones() -> None:
    """So gates.parquet keeps its shape and the heatmap script needs no special case."""
    fusion = GatedFusion(dims={"gnn": 256, "lstm": 256}, gate_enabled=False)
    gates = fusion({"gnn": torch.randn(3, 256), "lstm": torch.randn(3, 256)}).gates
    assert torch.equal(gates, torch.ones(3, 2))


# ---------------------------------------------------------------- branch assembly


def _module(branches: tuple[str, ...], **kwargs: object) -> AdmetLitModule:
    settings: dict[str, object] = {
        "dataset": "caco2_wang",
        "task": "regression",
        "metric": "mae",
        "node_dim": 30,
        "edge_dim": 8,
        "branches": branches,
        "vocab_size": 40,
        "descriptor_dim": 197,
        "fingerprint_dim": 2048,
    }
    settings.update(kwargs)
    return AdmetLitModule(**settings)  # type: ignore[arg-type]


def test_cnn_branch_expands_to_image_and_descriptor_paths() -> None:
    """06-EVALUATION §4a defines gnn+cnn as "the image AND descriptor views"."""
    assert BRANCH_PATHS["cnn"] == ("cnn", "descriptors")
    assert _module(("gnn", "cnn")).paths == ("gnn", "cnn", "descriptors")


def test_full_fusion_builds_all_four_paths() -> None:
    module = _module(("gnn", "lstm", "cnn"))
    assert module.paths == ("gnn", "lstm", "cnn", "descriptors")
    assert module.fusion is not None
    assert module.fusion.total_dim == 704


def test_a_single_path_skips_the_trunk() -> None:
    """Keeps the `gnn` cell meaning what it meant when phase 3 recorded results under that name."""
    module = _module(("gnn",))
    assert module.fusion is None
    assert module.head.in_dim == 256


def test_only_requested_encoders_are_built() -> None:
    """An unused branch would add parameters and make the ablation's cost column wrong."""
    module = _module(("gnn",))
    assert module.sequence is None
    assert module.image is None
    assert module.descriptor is None


def test_dnn_cannot_be_combined_with_a_fusion_branch() -> None:
    with pytest.raises(ValueError, match="standalone control"):
        _module(("gnn", "dnn"))


def test_unimplemented_branch_is_rejected() -> None:
    with pytest.raises(ValueError, match="not implemented"):
        _module(("transformer",))


def test_empty_branch_list_is_rejected() -> None:
    with pytest.raises(ValueError, match="at least one branch"):
        _module(())


def test_every_implemented_branch_can_be_built_alone() -> None:
    for branch in IMPLEMENTED_BRANCHES:
        assert _module((branch,)) is not None


def test_lstm_branch_without_a_vocabulary_is_refused() -> None:
    with pytest.raises(ValueError, match="needs vocab_size"):
        _module(("lstm",), vocab_size=0)


def test_dnn_without_feature_widths_is_refused() -> None:
    with pytest.raises(ValueError, match="needs fingerprint_dim"):
        _module(("dnn",), fingerprint_dim=0)


def test_cnn_branch_without_renders_fails_loudly() -> None:
    """Rather than training a three-path model while the record claims four."""

    class _Batch:
        num_graphs = 2
        descriptors = torch.randn(2, 197)

    module = _module(("cnn",))
    with pytest.raises(ValueError, match="without them"):
        module.encode(_Batch())
