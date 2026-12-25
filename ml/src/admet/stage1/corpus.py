"""Datasets over the unlabelled stage-1 corpus (21-STRATEGY section 3).

Featurisation happens here, in the dataset, rather than once to disk as it does for the labelled
layer (04-DATA section 9). That is a deliberate exception, not an oversight:

* stage-1 **wants** a different view of the same molecule on every epoch. Randomised SMILES and
  re-rendered depictions are the augmentation, so caching one fixed form would remove the thing
  the objective is training on.
* there are no labels, so none of the leakage machinery that rule protects applies here.

The labelled layer keeps its write-once discipline unchanged.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import Dataset

from admet.featurisers.augment import randomise_smiles
from admet.featurisers.graph import featurise_graph
from admet.featurisers.image import featurise_image
from admet.featurisers.tokens import encode, tokenise

logger = logging.getLogger(__name__)


class MaskedAtomDataset(Dataset[object]):
    """Graphs with a fraction of their atom features hidden, for the GNN objective.

    The task: hide 15% of atoms' features and predict them back from their neighbours. A network
    that can do that has had to learn which atoms plausibly sit next to which -- which is a large
    part of what "knowing chemistry" means for a message-passing model.

    The mask is redrawn per access, so the same molecule poses a different puzzle each epoch.
    """

    def __init__(self, smiles: list[str], *, mask_rate: float = 0.15) -> None:
        if not 0.0 < mask_rate < 1.0:
            raise ValueError(f"mask_rate must be in (0, 1), got {mask_rate}")
        self.smiles = smiles
        self.mask_rate = mask_rate

    def __len__(self) -> int:
        return len(self.smiles)

    def __getitem__(self, index: int) -> object:
        graph = featurise_graph(self.smiles[index])
        n_atoms = graph.x.shape[0]

        # At least one atom, or the batch could contain nothing to learn from.
        n_masked = max(1, round(n_atoms * self.mask_rate))
        chosen = torch.randperm(n_atoms)[:n_masked]

        # The answer is kept before the features are destroyed.
        graph.masked_index = chosen
        graph.masked_target = graph.x[chosen].clone()

        graph.x = graph.x.clone()
        graph.x[chosen] = 0.0
        return graph


class SmilesLanguageDataset(Dataset[object]):
    """Token sequences for next-token prediction, the LSTM objective.

    Each epoch sees a different valid SMILES for the same molecule, so the model learns the
    grammar of the language rather than memorising one spelling per structure.
    """

    def __init__(
        self,
        smiles: list[str],
        *,
        vocab: dict[str, int],
        max_len: int = 128,
        augment: bool = True,
    ) -> None:
        self.smiles = smiles
        self.vocab = vocab
        self.max_len = max_len
        self.augment = augment

    def __len__(self) -> int:
        return len(self.smiles)

    def __getitem__(self, index: int) -> object:
        text = self.smiles[index]
        if self.augment:
            text = randomise_smiles(text)
        ids, mask = encode(tokenise(text), vocab=self.vocab, max_len=self.max_len)
        return {
            "ids": torch.as_tensor(ids, dtype=torch.long),
            "mask": torch.as_tensor(mask, dtype=torch.long),
        }


class ContrastiveImageDataset(Dataset[object]):
    """Two augmented renderings of one molecule, for the CNN objective.

    The task: two drawings of the same molecule should embed together, drawings of different
    molecules apart. The two views differ because the SMILES is randomised before rendering, which
    changes the atom ordering and therefore the layout RDKit computes -- the same structure, drawn
    differently, which is exactly the invariance the branch needs.
    """

    def __init__(self, smiles: list[str], *, size: int = 224) -> None:
        self.smiles = smiles
        self.size = size

    def __len__(self) -> int:
        return len(self.smiles)

    def _render(self, text: str) -> torch.Tensor:
        try:
            array = featurise_image(text, size=self.size)
        except ValueError:
            array = np.zeros((1, self.size, self.size), dtype=np.uint8)
        return torch.as_tensor(array, dtype=torch.uint8)

    def __getitem__(self, index: int) -> object:
        text = self.smiles[index]
        return {
            "view_a": self._render(randomise_smiles(text)),
            "view_b": self._render(randomise_smiles(text)),
        }


def load_stage1_smiles(path: Path, *, limit: int | None = None) -> list[str]:
    """The corpus, as plain SMILES. Refuses a corpus carrying computed columns."""
    from admet.data.zinc import load_corpus

    smiles = load_corpus(path)
    if limit is not None:
        smiles = smiles[:limit]
    logger.info("stage-1 corpus: %d molecules from %s", len(smiles), path)
    return smiles


__all__ = [
    "ContrastiveImageDataset",
    "MaskedAtomDataset",
    "SmilesLanguageDataset",
    "load_stage1_smiles",
]
