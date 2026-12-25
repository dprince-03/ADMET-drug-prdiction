"""RDKit-rendered 2D depictions for the CNN branch (05-MODELS section 4, ADR-0014).

A molecule is drawn as a line figure and read as a 224x224 greyscale image. Unlike the folded
fingerprint this replaced, a depiction has genuine spatial locality: adjacent pixels belong to the
same bond, and a convolution's inductive bias is therefore doing real work.

Rendering is deterministic for a given molecule once coordinates are fixed. `Compute2DCoords` is
seeded so the same SMILES yields the same picture on every run -- without that, re-featurising would
produce a different image for the same molecule and R-1 reproducibility would be lost for this
branch alone, which would be a very confusing bug to chase.
"""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
import numpy.typing as npt
from rdkit import Chem
from rdkit.Chem import AllChem, Draw

logger = logging.getLogger(__name__)

#: Rendered edge length, per 05-MODELS section 4.
IMAGE_SIZE = 224

#: Fixed coordinate seed. Any constant works; it only has to be the same every run.
COORD_SEED = 0xC0FFEE


def _prepare(mol: Chem.Mol) -> Chem.Mol:
    """Give the molecule deterministic 2D coordinates to draw from."""
    prepared = Chem.Mol(mol)
    AllChem.Compute2DCoords(
        prepared,
        canonOrient=True,
        clearConfs=True,
        coordMap={},
        nFlipsPerSample=0,
        nSample=0,
        sampleSeed=COORD_SEED,
    )
    return prepared


def featurise_image(
    smiles: str,
    *,
    size: int = IMAGE_SIZE,
) -> npt.NDArray[np.uint8]:
    """Render one molecule to a `[1, size, size]` greyscale array.

    Shape is channel-first with a single channel, matching what `nn.Conv2d` expects and what the
    fingerprint featuriser did, so the data module needs no special case.

    Raises on an unparseable or atom-less molecule, exactly as the graph, fingerprint and descriptor
    featurisers do. `Chem.MolFromSmiles("")` returns a *valid atom-less* molecule rather than None,
    which is why the atom count is checked explicitly.
    """
    if size < 1:
        raise ValueError(f"size must be positive, got {size}")

    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError(f"could not parse SMILES for rendering: {smiles!r}")
    if mol.GetNumAtoms() == 0:
        raise ValueError(f"refusing to render an atom-less molecule: {smiles!r}")

    image = Draw.MolToImage(_prepare(mol), size=(size, size))
    # "L" is 8-bit greyscale. The depiction is a black line drawing on white, so colour carries
    # nothing except the occasional heteroatom label -- which the atom features already encode.
    grey = np.asarray(image.convert("L"), dtype=np.uint8)

    if grey.shape != (size, size):
        raise ValueError(f"expected a ({size}, {size}) render, got {grey.shape}")

    return grey[np.newaxis, :, :]


def featurise_images(
    smiles: list[str],
    *,
    size: int = IMAGE_SIZE,
) -> npt.NDArray[np.uint8]:
    """Render a list of molecules to `[N, 1, size, size]`.

    Stored as `uint8` rather than float32: a 224x224 float32 image is 200 KB and the same image as
    uint8 is 50 KB, which over ~90,000 molecules is the difference between 18 GB and 4.5 GB on disk.
    Scaling to [0, 1] happens in the data module, on the fly, where it costs nothing.
    """
    if not smiles:
        return np.zeros((0, 1, size, size), dtype=np.uint8)

    out = np.zeros((len(smiles), 1, size, size), dtype=np.uint8)
    for i, item in enumerate(smiles):
        out[i] = featurise_image(item, size=size)
    return out


def image_shape(config: Any = None) -> tuple[int, int, int]:
    """The configured render shape, for gate checks and model construction."""
    size = IMAGE_SIZE
    if config is not None:
        value = None
        if isinstance(config, dict):
            value = config.get("image_size")
        else:
            value = getattr(config, "image_size", None)
        if value is not None:
            size = int(value)
    return (1, size, size)
