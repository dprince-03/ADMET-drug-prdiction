"""The assembled encoder-decoder. Product in, reactant SMILES out."""

from __future__ import annotations

from torch import nn


class RetroSeq2Seq(nn.Module):
    def __init__(self, *, encoder: nn.Module, decoder: nn.Module) -> None:
        raise NotImplementedError
