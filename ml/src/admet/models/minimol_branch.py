"""The MiniMol branch: a head over cached foundation-model embeddings.

MiniMol's own paper feeds its embeddings to a simple MLP, and our ablation reached the same
conclusion from the other side -- the DNN baseline wins because fingerprints and descriptors are
already a good representation, and a GNN trained on 447 examples cannot build one. MiniMol
supplies the representation; this module is the "rest".

The embeddings are computed once and cached (see `admet.featurisers.minimol_embed`), because
graphium cannot be installed alongside this project's torch. That makes the frozen mode exact and
the fine-tuned mode unavailable here; ADR-0014 records the trade.

Attribution: MiniMol, Klaeser et al., arXiv:2404.14986, MIT (Graphcore Ltd, 2024). Every result
from this branch is labelled as using third-party weights.
"""

from __future__ import annotations

import torch
from torch import nn

from admet.featurisers.minimol_embed import EMBEDDING_DIM


class MiniMolHead(nn.Module):
    """Projects a cached MiniMol embedding into the fusion trunk.

    Deliberately shallow. The representation is the expensive part and it is already made; a deep
    stack here would only add parameters for the small endpoints to overfit, which is the exact
    failure the from-scratch GNN demonstrated.
    """

    def __init__(
        self,
        *,
        in_dim: int = EMBEDDING_DIM,
        hidden: int = 256,
        out_dim: int = 256,
        dropout: float = 0.1,
        normalise: bool = True,
    ) -> None:
        super().__init__()
        self.in_dim = in_dim
        # LayerNorm first: the embeddings arrive on whatever scale MiniMol's final layer produced,
        # and this branch is concatenated with others that were standardised. Without it the
        # fusion gate sees paths on different scales and its weights stop being comparable.
        self.normalise = nn.LayerNorm(in_dim) if normalise else nn.Identity()
        self.project = nn.Sequential(
            nn.Linear(in_dim, hidden),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden, out_dim),
        )

    def forward(self, embeddings: torch.Tensor) -> torch.Tensor:
        if embeddings.shape[-1] != self.in_dim:
            raise ValueError(
                f"MiniMol head expected {self.in_dim} features, got {embeddings.shape[-1]}"
            )
        projected: torch.Tensor = self.project(self.normalise(embeddings.float()))
        return projected
