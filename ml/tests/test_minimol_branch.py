"""The MiniMol branch and its cached-embedding featuriser."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import torch

from admet.featurisers.minimol_embed import (
    EMBEDDING_DIM,
    PROVENANCE_NAME,
    check_alignment,
    embedding_path,
    embedding_provenance,
    load_embedding_rows,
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
    write_embeddings(smiles, written, dataset="toy", root=tmp_path)
    loaded = load_embeddings("toy", root=tmp_path)
    assert loaded.shape == (2, EMBEDDING_DIM)
    assert np.allclose(loaded, written, atol=1e-6)


def test_one_array_per_dataset_not_per_split(tmp_path: Path) -> None:
    """Folds index into the matrix, exactly as they do for fingerprints, graphs and renders.

    Writing a file per split would need its own row-order contract for `train` and `val`, which
    exist only relative to a seed -- five seeds would mean five copies and five chances to
    misalign.
    """
    write_embeddings(
        ["CCO"], np.zeros((1, EMBEDDING_DIM), np.float32), dataset="toy", root=tmp_path
    )
    assert embedding_path("toy", root=tmp_path) == tmp_path / "toy" / "minimol.npy"
    assert embedding_path("toy", root=tmp_path).is_file()


def test_fold_rows_are_read_by_index(tmp_path: Path) -> None:
    written = np.arange(3 * EMBEDDING_DIM, dtype=np.float32).reshape(3, EMBEDDING_DIM)
    write_embeddings(["A", "B", "C"], written, dataset="toy", root=tmp_path)
    rows = load_embedding_rows("toy", [2, 0], root=tmp_path)
    assert np.allclose(rows[0], written[2])
    assert np.allclose(rows[1], written[0])


def test_writing_refuses_a_length_mismatch(tmp_path: Path) -> None:
    """Three molecules and two embeddings would silently pair row 2 with molecule 3."""
    with pytest.raises(ValueError, match="3 molecules but 2 embeddings"):
        write_embeddings(
            ["CCO", "CC", "CCC"],
            np.zeros((2, EMBEDDING_DIM), dtype=np.float32),
            dataset="toy",
            root=tmp_path,
        )


def test_missing_cache_raises_rather_than_zero_filling(tmp_path: Path) -> None:
    """A zero-filled branch trains to a plausible number that means nothing."""
    with pytest.raises(FileNotFoundError, match="graphium"):
        load_embeddings("toy", root=tmp_path)


def test_wrong_cached_width_is_caught_on_load(tmp_path: Path) -> None:
    write_embeddings(["CCO"], np.zeros((1, 64), dtype=np.float32), dataset="toy", root=tmp_path)
    with pytest.raises(ValueError, match=r"\[n, 512\]"):
        load_embeddings("toy", root=tmp_path)


def test_alignment_check_catches_a_reordered_dataset(tmp_path: Path) -> None:
    """The failure no loss curve can show: every row still has 512 numbers, all of them wrong.

    If the processed file is re-cleaned and its rows move, the cached matrix is still the right
    shape and the model still trains -- each molecule simply gets another molecule's vector.
    """
    write_embeddings(
        ["CCO", "CC(=O)O"], np.zeros((2, EMBEDDING_DIM), np.float32), dataset="toy", root=tmp_path
    )
    check_alignment("toy", ["CCO", "CC(=O)O"], root=tmp_path)  # unchanged: passes
    with pytest.raises(ValueError, match="different molecules"):
        check_alignment("toy", ["CC(=O)O", "CCO"], root=tmp_path)


def test_provenance_is_read_back_for_the_run_record(tmp_path: Path) -> None:
    write_embeddings(
        ["CCO"], np.zeros((1, EMBEDDING_DIM), np.float32), dataset="toy", root=tmp_path
    )
    (tmp_path / PROVENANCE_NAME).write_text(
        json.dumps(
            {
                "minimol_version": "1.3.5",
                "extraction_git_sha": "abc123",
                "files": {"toy/minimol.npy": {"sha256": "deadbeef", "n_rows": 1, "dim": 512}},
            }
        )
    )
    assert embedding_provenance("toy", root=tmp_path) == {
        "minimol_version": "1.3.5",
        "minimol_extraction_sha": "abc123",
        "minimol_embedding_sha256": "deadbeef",
    }


def test_embeddings_without_provenance_are_refused(tmp_path: Path) -> None:
    """Vectors whose origin is unrecorded cannot be compared with any other row."""
    write_embeddings(
        ["CCO"], np.zeros((1, EMBEDDING_DIM), np.float32), dataset="toy", root=tmp_path
    )
    with pytest.raises(FileNotFoundError, match="cannot be traced"):
        embedding_provenance("toy", root=tmp_path)


def test_provenance_for_another_dataset_is_not_accepted(tmp_path: Path) -> None:
    """A row must not claim a hash that covers some other endpoint's vectors."""
    (tmp_path / PROVENANCE_NAME).write_text(
        json.dumps({"files": {"other/minimol.npy": {"sha256": "deadbeef"}}})
    )
    with pytest.raises(KeyError, match="records no entry"):
        embedding_provenance("toy", root=tmp_path)
