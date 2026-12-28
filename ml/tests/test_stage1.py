"""Stage-1: augmentation, the ZINC corpus, the three objectives, and transfer into stage 2."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd
import pytest
import torch

# Aliased: pytest would otherwise collect the imported `test_split_keys` as a test case.
from admet.data.zinc import FORBIDDEN_COLUMNS, load_corpus, read_raw
from admet.data.zinc import test_split_keys as collect_test_split_keys
from admet.featurisers.augment import augmentations, is_same_molecule, randomise_smiles
from admet.featurisers.graph import edge_feature_dim, node_feature_dim
from admet.models.lit_module import AdmetLitModule
from admet.stage1.objectives import (
    ContrastiveImagePretrainer,
    MaskedAtomPretrainer,
    SmilesLanguageModel,
)
from admet.stage1.train import load_stage1_encoder

ASPIRIN = "CC(=O)Oc1ccccc1C(=O)O"
CAFFEINE = "Cn1c(=O)c2c(ncn2C)n(C)c1=O"


# ---------------------------------------------------------------- augmentation


def test_augmentation_preserves_the_molecule() -> None:
    """The one property every variant must have.

    An augmentation that quietly changed the structure would be undetectable during training and
    would corrupt every label attached to it.
    """
    for variant in augmentations(ASPIRIN, count=5):
        assert is_same_molecule(ASPIRIN, variant)


def test_augmentation_actually_varies() -> None:
    variants = augmentations(ASPIRIN, count=5)
    assert len(variants) > 1
    assert len(set(variants)) == len(variants)


def test_canonical_form_comes_first() -> None:
    """So a caller averaging over the list always includes the string used elsewhere."""
    from rdkit import Chem

    assert augmentations(ASPIRIN)[0] == Chem.MolToSmiles(Chem.MolFromSmiles(ASPIRIN))


def test_seeded_augmentation_is_reproducible() -> None:
    """RDKit's randomisation draws from the global stream; R-1 needs a seeded path."""
    assert randomise_smiles(ASPIRIN, seed=7) == randomise_smiles(ASPIRIN, seed=7)


def test_a_symmetric_molecule_yields_fewer_variants_without_padding() -> None:
    """Benzene has one form. Padding with repeats would weight it in a TTA average."""
    variants = augmentations("c1ccccc1", count=5)
    assert len(variants) == len(set(variants))


def test_unparseable_input_passes_through_rather_than_raising() -> None:
    """Augmentation runs inside the training loop; raising would abort a sweep over one bad row."""
    assert randomise_smiles("not-a-molecule") == "not-a-molecule"


def test_augmentation_count_must_be_positive() -> None:
    with pytest.raises(ValueError, match="count must be positive"):
        augmentations(ASPIRIN, count=0)


# ---------------------------------------------------------------- the corpus


def test_read_raw_keeps_only_structures(tmp_path: Path) -> None:
    """logP, qed and SAS are RDKit functions of the molecule and may never become labels."""
    path = tmp_path / "zinc.csv"
    pd.DataFrame(
        {"smiles": [ASPIRIN, CAFFEINE], "logP": [1.0, 2.0], "qed": [0.5, 0.6], "SAS": [2.0, 3.0]}
    ).to_csv(path, index=False)

    frame = read_raw(path)
    assert list(frame.columns) == ["smiles_raw"]
    for column in FORBIDDEN_COLUMNS:
        assert column not in frame.columns


def test_read_raw_refuses_a_file_without_smiles(tmp_path: Path) -> None:
    path = tmp_path / "bad.csv"
    pd.DataFrame({"logP": [1.0]}).to_csv(path, index=False)
    with pytest.raises(ValueError, match="no smiles column"):
        read_raw(path)


def test_load_corpus_refuses_computed_columns(tmp_path: Path) -> None:
    """A corpus carrying them is a corpus someone could train a label from."""
    path = tmp_path / "corpus.parquet"
    pd.DataFrame({"smiles": [ASPIRIN], "inchikey": ["X"], "logP": [1.0]}).to_parquet(path)
    with pytest.raises(ValueError, match="computed columns"):
        load_corpus(path)


def test_load_corpus_returns_plain_strings(tmp_path: Path) -> None:
    """Strings, not a frame, so there is no column a caller could mistake for a label."""
    path = tmp_path / "corpus.parquet"
    pd.DataFrame({"smiles": [ASPIRIN, CAFFEINE], "inchikey": ["A", "B"]}).to_parquet(path)
    assert load_corpus(path) == [ASPIRIN, CAFFEINE]


def test_test_split_keys_reads_only_the_test_rows(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    processed.mkdir()
    pd.DataFrame(
        {
            "smiles": [ASPIRIN, CAFFEINE],
            "inchikey": ["TESTKEY", "TRAINKEY"],
            "split": ["test", "train_val"],
        }
    ).to_parquet(processed / "endpoint.parquet")
    assert collect_test_split_keys(processed) == {"TESTKEY"}


def test_test_split_keys_refuses_an_empty_directory(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="no processed endpoints"):
        collect_test_split_keys(tmp_path)


# ---------------------------------------------------------------- objectives


def test_masked_atom_objective_predicts_atom_width() -> None:
    model = MaskedAtomPretrainer(node_dim=node_feature_dim(), edge_dim=edge_feature_dim())
    assert model.predictor[-1].out_features == node_feature_dim()


def test_language_model_starts_at_chance() -> None:
    """A correctly formed cross-entropy over V tokens starts near ln(V).

    Catches a mis-shaped reshape or an off-by-one in the shift, both of which produce a loss that
    trains to something plausible while learning the wrong task.
    """
    vocab_size = 40
    model = SmilesLanguageModel(vocab_size=vocab_size)
    ids = torch.randint(1, vocab_size, (8, 32))
    loss = float(model._step({"ids": ids, "mask": torch.ones_like(ids)}))
    assert abs(loss - math.log(vocab_size)) < 0.6


def test_language_model_ignores_padding_in_its_loss() -> None:
    """Otherwise the model scores well by predicting <pad> on every short molecule."""
    assert SmilesLanguageModel(vocab_size=40).loss.ignore_index == 0


def test_language_model_is_unidirectional() -> None:
    """A bidirectional LSTM sees the token it is asked to predict, making the task trivial."""
    assert SmilesLanguageModel(vocab_size=40).lstm.bidirectional is False


def test_transfer_state_excludes_the_reverse_direction() -> None:
    """Stage 2 is bidirectional, so only the forward tensors can be adopted element-wise."""
    state = SmilesLanguageModel(vocab_size=40).transfer_state()
    assert state
    assert not any(name.endswith("_reverse") for name in state)
    assert "embedding.weight" in state


@pytest.mark.parametrize("batch", [8, 32])
def test_contrastive_loss_starts_at_chance(batch: int) -> None:
    """NT-Xent over 2N samples with one positive each starts near ln(2N - 1).

    Checked at temperature 1.0, not the training default of 0.1. The ln(2N - 1) identity holds
    only when the logits are near-uniform; dividing random cosine similarities by 0.1 gives them
    enough spread to push the expected loss measurably above it (0.11 at batch 32), so asserting
    it at the training temperature would be testing the arithmetic of the temperature rather than
    the correctness of the loss.

    What this does catch is a mis-specified positive index or a broken self-similarity mask,
    either of which moves the loss far from chance in one direction or the other.
    """
    torch.manual_seed(0)
    model = ContrastiveImagePretrainer(temperature=1.0)
    left = torch.nn.functional.normalize(torch.randn(batch, 128), dim=-1)
    right = torch.nn.functional.normalize(torch.randn(batch, 128), dim=-1)
    loss = float(model._nt_xent(left, right))
    assert abs(loss - math.log(2 * batch - 1)) < 0.1


def test_contrastive_loss_rewards_matching_views() -> None:
    """Identical views must score far better than random ones, or the objective is inverted."""
    model = ContrastiveImagePretrainer()
    anchor = torch.nn.functional.normalize(torch.randn(8, 64), dim=-1)
    matched = float(model._nt_xent(anchor, anchor))
    random = float(
        model._nt_xent(anchor, torch.nn.functional.normalize(torch.randn(8, 64), dim=-1))
    )
    assert matched < random


def test_contrastive_loss_survives_a_single_sample_batch() -> None:
    """With one molecule there are no negatives; the loss is degenerate, not an exception."""
    model = ContrastiveImagePretrainer()
    one = torch.nn.functional.normalize(torch.randn(1, 64), dim=-1)
    assert float(model._nt_xent(one, one)) == 0.0


def test_contrastive_temperature_must_be_positive() -> None:
    with pytest.raises(ValueError, match="temperature must be positive"):
        ContrastiveImagePretrainer(temperature=0.0)


# ---------------------------------------------------------------- transfer into stage 2


def _stage2(branches: tuple[str, ...] = ("gnn",)) -> AdmetLitModule:
    return AdmetLitModule(
        dataset="caco2_wang",
        task="regression",
        metric="mae",
        node_dim=node_feature_dim(),
        edge_dim=edge_feature_dim(),
        branches=branches,
        vocab_size=40,
        descriptor_dim=197,
        fingerprint_dim=2048,
    )


def test_stage1_weights_transfer_and_change_the_model(tmp_path: Path) -> None:
    pretrainer = MaskedAtomPretrainer(node_dim=node_feature_dim(), edge_dim=edge_feature_dim())
    checkpoint = tmp_path / "gnn.ckpt"
    torch.save({"state_dict": pretrainer.state_dict()}, checkpoint)

    module = _stage2()
    assert module.gnn is not None
    before = module.gnn.convs[0].nn[0].weight.detach().clone()

    adopted = load_stage1_encoder(module, checkpoint, branch="gnn")
    after = module.gnn.convs[0].nn[0].weight.detach()

    assert adopted > 0
    assert not torch.equal(before, after), "weights were reported as adopted but did not change"


def test_transfer_reports_zero_rather_than_pretending(tmp_path: Path) -> None:
    """A stage1 run that secretly trained from scratch would invalidate the whole regime axis."""
    checkpoint = tmp_path / "gnn.ckpt"
    torch.save({"state_dict": {"nothing.matching": torch.zeros(3)}}, checkpoint)
    assert load_stage1_encoder(_stage2(), checkpoint, branch="gnn") == 0


def test_transfer_can_be_made_strict(tmp_path: Path) -> None:
    checkpoint = tmp_path / "gnn.ckpt"
    torch.save({"state_dict": {"nothing.matching": torch.zeros(3)}}, checkpoint)
    with pytest.raises(ValueError, match="no stage-1 tensors matched"):
        load_stage1_encoder(_stage2(), checkpoint, branch="gnn", strict=True)


def test_transfer_refuses_a_branch_the_model_does_not_have(tmp_path: Path) -> None:
    checkpoint = tmp_path / "lstm.ckpt"
    torch.save({"state_dict": {}}, checkpoint)
    with pytest.raises(ValueError, match="no sequence branch"):
        load_stage1_encoder(_stage2(("gnn",)), checkpoint, branch="lstm")
