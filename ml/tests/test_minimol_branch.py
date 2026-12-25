"""The MiniMol branch and its cached-embedding featuriser."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import torch

from admet.featurisers.minimol_embed import (
    EMBEDDING_DIM,
    load_embeddings,
    write_embeddings,
)
from admet.models.fusion import PATHS
from admet.models.lit_module import BRANCH_PATHS, IMPLEMENTED_BRANCHES
from admet.models.minimol_branch import MiniMolHead


def test_head_projects_to_the_declared_width() -> None:
    head = MiniMolHead(out_dim=256)
    assert head(torch.randn(4, EMBEDDING_DIM)).shape == (4, 256)


def test_head_refuses_the_wrong_embedding_width() -> None:
    """A silently reshaped embedding would pair each molecule with part of another's."""
    with pytest.raises(ValueError, match="expected 512 features"):
        MiniMolHead()(torch.randn(4, 256))


def test_head_normalises_by_default() -> None:
    """The embeddings arrive on MiniMol's own scale; the other fusion paths are standardised."""
    assert isinstance(MiniMolHead().normalise, torch.nn.LayerNorm)


def test_minimol_is_a_registered_branch_and_a_fusion_path() -> None:
    assert "minimol" in IMPLEMENTED_BRANCHES
    assert BRANCH_PATHS["minimol"] == ("minimol",)
    assert "minimol" in PATHS


def test_embeddings_round_trip(tmp_path: Path) -> None:
    smiles = ["CCO", "CC(=O)O"]
    written = np.random.default_rng(0).standard_normal((2, EMBEDDING_DIM)).astype(np.float32)
    write_embeddings(smiles, written, dataset="toy", split="train", root=tmp_path)
    loaded = load_embeddings("toy", "train", root=tmp_path)
    assert loaded.shape == (2, EMBEDDING_DIM)
    assert np.allclose(loaded, written, atol=1e-6)


def test_writing_refuses_a_length_mismatch(tmp_path: Path) -> None:
    """Three molecules and two embeddings would silently pair row 2 with molecule 3."""
    with pytest.raises(ValueError, match="3 molecules but 2 embeddings"):
        write_embeddings(
            ["CCO", "CC", "CCC"],
            np.zeros((2, EMBEDDING_DIM), dtype=np.float32),
            dataset="toy",
            split="train",
            root=tmp_path,
        )


def test_missing_cache_raises_rather_than_zero_filling(tmp_path: Path) -> None:
    """A zero-filled branch trains to a plausible number that means nothing."""
    with pytest.raises(FileNotFoundError, match="graphium"):
        load_embeddings("toy", "train", root=tmp_path)


def test_wrong_cached_width_is_caught_on_load(tmp_path: Path) -> None:
    write_embeddings(
        ["CCO"], np.zeros((1, 64), dtype=np.float32), dataset="toy", split="train", root=tmp_path
    )
    with pytest.raises(ValueError, match="512-dimensional"):
        load_embeddings("toy", "train", root=tmp_path)
