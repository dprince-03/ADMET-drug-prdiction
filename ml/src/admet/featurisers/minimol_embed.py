"""MiniMol embeddings as a cached featuriser.

Why this is a featuriser and not a branch that runs in the training loop.

MiniMol depends on `graphium==2.4.7`, which pins `torch-sparse`, `torch-scatter`, `torch-cluster`
and `torch-spline-conv`. Those compile against a specific torch, and this project runs torch 2.15
with CUDA 13.2 -- years newer than anything graphium was built for. Installing it into the
training environment risks breaking a working PyTorch Geometric install for every other branch.

So MiniMol runs in its own environment, once, and writes a 512-dimensional vector per molecule to
disk. Training reads the vectors. This follows the rule the project already holds for every other
view (04-DATA section 9: featurise once, to disk, never inside a dataloader), and it isolates a
heavy dependency behind a file.

**On-disk shape.** `<featurised>/<dataset>/minimol.npy`, `[n_molecules, 512]`, in the row order of
`<processed>/<dataset>.parquet` -- the same convention `fingerprints.npy`, `graphs.pt` and
`images.npy` already use, so the existing per-seed `fold_index.json` indexes it unchanged and one
copy on disk serves all five seeds. `minimol_smiles.json` sits alongside so the alignment can be
checked rather than assumed.

**Provenance, because these vectors sit between the model and every result.** Re-extracting with a
different minimol version, a different environment or changed extraction code changes the vectors,
and every number computed from them becomes incomparable to the ones before -- with nothing in the
run record showing it. `scripts/extract_minimol.py` therefore writes `minimol_provenance.json`,
and :func:`embedding_provenance` reads it back into the run record next to `git_sha` and
`data_hash`.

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

import json
import logging
from pathlib import Path

import numpy as np
import numpy.typing as npt

logger = logging.getLogger(__name__)

#: MiniMol v1 produces a fixed 512-dimensional embedding per molecule.
EMBEDDING_DIM = 512

#: Written by `scripts/extract_minimol.py`, at the root of the featurised directory.
PROVENANCE_NAME = "minimol_provenance.json"

_MISSING = (
    "no MiniMol embeddings for {dataset} at {path}. Run "
    "`python -I scripts/extract_minimol.py --dataset {dataset}` in the MiniMol environment "
    "(envs/minimol-requirements.txt); the training environment does not carry graphium."
)


def embedding_path(dataset: str, *, root: Path) -> Path:
    """Where this dataset's embedding matrix lives."""
    return Path(root) / dataset / "minimol.npy"


def smiles_path(dataset: str, *, root: Path) -> Path:
    """The SMILES the matrix was computed from, in the same row order."""
    return Path(root) / dataset / "minimol_smiles.json"


def load_embeddings(dataset: str, *, root: Path) -> npt.NDArray[np.float32]:
    """Read the whole matrix, `[n_molecules, 512]`, in processed-parquet row order.

    Raises rather than returning zeros when the cache is absent: a silently zero-filled branch
    trains to a plausible-looking number that means nothing, which is the failure mode this
    repository exists to avoid.
    """
    path = embedding_path(dataset, root=root)
    if not path.is_file():
        raise FileNotFoundError(_MISSING.format(dataset=dataset, path=path))
    matrix = np.asarray(np.load(path), dtype=np.float32)
    if matrix.ndim != 2 or matrix.shape[1] != EMBEDDING_DIM:
        raise ValueError(
            f"expected [n, {EMBEDDING_DIM}] MiniMol embeddings, got {matrix.shape} from {path}"
        )
    return matrix


def load_embedding_rows(dataset: str, index: list[int], *, root: Path) -> npt.NDArray[np.float32]:
    """Read only the rows a fold needs, memory-mapping the rest.

    Same approach as the rendered images in :func:`admet.data.prepare.load_fold`: for the largest
    endpoint the whole matrix is 13,031 x 512 floats, so this is about keeping the habit
    consistent rather than about this array being large.
    """
    path = embedding_path(dataset, root=root)
    if not path.is_file():
        raise FileNotFoundError(_MISSING.format(dataset=dataset, path=path))
    mapped = np.load(path, mmap_mode="r")
    if mapped.ndim != 2 or mapped.shape[1] != EMBEDDING_DIM:
        raise ValueError(
            f"expected [n, {EMBEDDING_DIM}] MiniMol embeddings, got {mapped.shape} from {path}"
        )
    return np.asarray(mapped[index], dtype=np.float32)


def check_alignment(dataset: str, smiles: list[str], *, root: Path) -> None:
    """Fail if the cached matrix was computed from different molecules, or a different order.

    This is the failure that cannot be seen from the loss curve: every row still has 512 numbers,
    the model still trains, and each molecule is simply described by some other molecule's
    representation. Checked explicitly because nothing else downstream can catch it.
    """
    path = smiles_path(dataset, root=root)
    if not path.is_file():
        logger.warning(
            "minimol: %s has no %s, so row alignment cannot be verified for %s",
            root,
            path.name,
            dataset,
        )
        return
    cached = json.loads(path.read_text())
    if list(cached) != list(smiles):
        raise ValueError(
            f"MiniMol embeddings for {dataset} were computed from different molecules than "
            f"{len(smiles)} now in the processed file ({len(cached)} cached). Re-extract with "
            "--overwrite; training on these would pair each molecule with another's vector."
        )


def write_embeddings(
    smiles: list[str],
    embeddings: npt.NDArray[np.float32],
    *,
    dataset: str,
    root: Path,
) -> Path:
    """Write the matrix and the SMILES it came from, so the order can be checked, not assumed."""
    if len(smiles) != len(embeddings):
        raise ValueError(
            f"{len(smiles)} molecules but {len(embeddings)} embeddings -- a mismatch here would "
            "silently pair each molecule with another's representation"
        )
    path = embedding_path(dataset, root=root)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.save(path, np.asarray(embeddings, dtype=np.float32))
    smiles_path(dataset, root=root).write_text(json.dumps(list(smiles), indent=0) + "\n")
    logger.info("minimol: %d embeddings -> %s", len(smiles), path)
    return path


def embedding_provenance(dataset: str, *, root: Path) -> dict[str, str]:
    """What produced this dataset's vectors, for the run record.

    Returns `minimol_version`, `minimol_extraction_sha` and `minimol_embedding_sha256`. The last
    is the hash of this dataset's array specifically, so a re-extraction of one endpoint is
    visible in that endpoint's rows and nowhere else.

    Raises when the provenance file is missing. Embeddings whose origin is unrecorded are the
    situation this file exists to prevent; accepting them quietly would mean a results table that
    cannot say which representation produced it.
    """
    path = Path(root) / PROVENANCE_NAME
    if not path.is_file():
        raise FileNotFoundError(
            f"{path} is missing, so the MiniMol embeddings cannot be traced to a version or a "
            "commit. Re-run scripts/extract_minimol.py, which writes it."
        )
    record = json.loads(path.read_text())
    key = str(embedding_path(dataset, root=root).relative_to(Path(root)))
    entry = record.get("files", {}).get(key)
    if entry is None:
        raise KeyError(
            f"{path} records no entry for {key}. Re-extract {dataset}; a results row would "
            "otherwise claim a provenance that covers some other dataset's vectors."
        )
    return {
        "minimol_version": str(record.get("minimol_version", "unknown")),
        "minimol_extraction_sha": str(record.get("extraction_git_sha", "unknown")),
        "minimol_embedding_sha256": str(entry.get("sha256", "unknown")),
    }
