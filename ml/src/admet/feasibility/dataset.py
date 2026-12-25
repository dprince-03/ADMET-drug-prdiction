"""Torch dataset and collation for the retrosynthesis pairs."""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
import torch
from torch import Tensor
from torch.utils.data import DataLoader, Dataset

from admet.feasibility.vocab import ReactionVocab

logger = logging.getLogger(__name__)


class ReactionDataset(Dataset[dict[str, Tensor]]):
    """(product -> reactants) pairs as token ids."""

    def __init__(self, frame: pd.DataFrame, vocab: ReactionVocab) -> None:
        if "product" not in frame.columns or "reactants" not in frame.columns:
            raise ValueError("a reaction frame needs `product` and `reactants` columns")
        self.products: list[str] = [str(value) for value in frame["product"]]
        self.reactants: list[str] = [str(value) for value in frame["reactants"]]
        self.vocab = vocab

    def __len__(self) -> int:
        return len(self.products)

    def __getitem__(self, index: int) -> dict[str, Tensor]:
        return {
            "source": torch.tensor(self.vocab.encode(self.products[index]), dtype=torch.long),
            "target": torch.tensor(self.vocab.encode(self.reactants[index]), dtype=torch.long),
        }


def collate(batch: list[dict[str, Tensor]], *, pad_id: int = 0) -> dict[str, Tensor]:
    """Pad to the longest sequence in THIS batch and record the true lengths.

    Lengths are carried, not inferred from the padding, because `pad_id` is a legal id to see
    inside a sequence only if something has gone wrong -- and inferring would then hide it.
    """
    sources = [item["source"] for item in batch]
    targets = [item["target"] for item in batch]
    source_max = max(len(item) for item in sources)
    target_max = max(len(item) for item in targets)

    def _pad(items: list[Tensor], width: int) -> Tensor:
        out = torch.full((len(items), width), pad_id, dtype=torch.long)
        for row, item in enumerate(items):
            out[row, : len(item)] = item
        return out

    return {
        "source": _pad(sources, source_max),
        "source_lengths": torch.tensor([len(item) for item in sources], dtype=torch.long),
        "target": _pad(targets, target_max),
        "target_lengths": torch.tensor([len(item) for item in targets], dtype=torch.long),
    }


def load_split(path: Path, split: str) -> pd.DataFrame:
    frame = pd.read_parquet(path)
    selected = frame[frame["split"] == split].reset_index(drop=True)
    if selected.empty:
        raise ValueError(f"no rows with split={split!r} in {path}")
    return selected


def make_loader(
    frame: pd.DataFrame,
    vocab: ReactionVocab,
    *,
    batch_size: int = 64,
    shuffle: bool = False,
    num_workers: int = 2,
) -> DataLoader[dict[str, Tensor]]:
    return DataLoader(
        ReactionDataset(frame, vocab),
        batch_size=batch_size,
        shuffle=shuffle,
        num_workers=num_workers,
        collate_fn=lambda batch: collate(batch, pad_id=vocab.pad_id),
        persistent_workers=num_workers > 0,
    )


__all__ = ["ReactionDataset", "collate", "load_split", "make_loader"]
