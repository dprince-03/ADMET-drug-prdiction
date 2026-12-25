"""MiniMol embeddings as a cached featuriser.

Why this is a featuriser and not a branch that runs in the training loop.

MiniMol depends on `graphium==2.4.7`, which pins `torch-sparse`, `torch-scatter`, `torch-cluster`
and `torch-spline-conv`. Those compile against a specific torch, and this project runs torch 2.15
with CUDA 13.2 -- years newer than anything graphium was built for. Installing it into the
training environment risks breaking a working PyTorch Geometric install for every other branch.

So MiniMol runs in its own environment, once, and writes a 512-dimensional vector per molecule to
disk. Training reads the vectors. This follows the rule the project already holds for every other
view (04-DATA section 9: featurise once, to disk, never inside a dataloader), and it isolates a
heavy dependency behind a Parquet file.

**What this costs, stated rather than discovered later.** Frozen-embedding use is fully supported
and is how MiniMol was designed to be used -- its own paper feeds the embeddings to a simple MLP.
Fine-tuning the encoder end to end is NOT possible through cached vectors; the gradient cannot
reach weights that are not in the process. Comparing both modes therefore needs graphium
installed in the training environment, and that is a separate decision with the dependency risk
above attached to it.

Attribution: MiniMol, Klaeser et al., arXiv:2404.14986, MIT licence (Graphcore Ltd, 2024).
See ADR-0014 for the licence basis and its qualification.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import numpy.typing as npt
import pandas as pd

logger = logging.getLogger(__name__)

#: MiniMol v1 produces a fixed 512-dimensional embedding per molecule.
EMBEDDING_DIM = 512


def embedding_path(dataset: str, split: str, *, root: Path) -> Path:
    return Path(root) / dataset / f"minimol_{split}.parquet"


def load_embeddings(dataset: str, split: str, *, root: Path) -> npt.NDArray[np.float32]:
    """Read the cached matrix, `[n_molecules, 512]`, in the fold's own row order.

    Raises rather than returning zeros when the cache is absent: a silently zero-filled branch
    trains to a plausible-looking number that means nothing, which is the failure mode this
    repository exists to avoid.
    """
    path = embedding_path(dataset, split, root=root)
    if not path.is_file():
        raise FileNotFoundError(
            f"no MiniMol embeddings for {dataset}/{split} at {path}. Run "
            f"`admet featurise minimol --dataset {dataset}` in the MiniMol environment first; "
            "the training environment does not carry graphium."
        )
    frame = pd.read_parquet(path)
    # list(...) rather than .to_numpy(): pandas hands back an object array of arrays, which
    # np.stack accepts at runtime but which the stubs reject, and silencing that would hide a
    # genuine shape error here.
    matrix = np.stack([np.asarray(row, dtype=np.float32) for row in frame["embedding"]])
    if matrix.shape[1] != EMBEDDING_DIM:
        raise ValueError(
            f"expected {EMBEDDING_DIM}-dimensional MiniMol embeddings, got {matrix.shape[1]}"
        )
    return matrix


def write_embeddings(
    smiles: list[str],
    embeddings: npt.NDArray[np.float32],
    *,
    dataset: str,
    split: str,
    root: Path,
) -> Path:
    """Write one row per molecule, carrying the SMILES so the order can be checked, not assumed."""
    if len(smiles) != len(embeddings):
        raise ValueError(
            f"{len(smiles)} molecules but {len(embeddings)} embeddings -- a mismatch here would "
            "silently pair each molecule with another's representation"
        )
    path = embedding_path(dataset, split, root=root)
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {"smiles": smiles, "embedding": [row.astype(np.float32) for row in embeddings]}
    ).to_parquet(path, index=False)
    logger.info("minimol: %d embeddings -> %s", len(smiles), path)
    return path
