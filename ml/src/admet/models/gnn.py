"""GINE encoder over the molecular graph. Output [B, 256] (05-MODELS section 2)."""

from __future__ import annotations

from typing import Any

import torch
from torch import nn
from torch_geometric.nn import GINEConv, global_max_pool, global_mean_pool


class GINEEncoder(nn.Module):
    """Edge-featured GIN. Reads its input dimensions from the featuriser config, not constants.

    GINE rather than plain GIN because bond features matter here: aromaticity, conjugation and ring
    membership change what a bond means, and GIN would discard all of it. `GINEConv` adds the edge
    embedding to the neighbour's node embedding before the MLP, which is why `edge_dim` must be
    projected to `hidden` rather than used raw.

    Residual connections start at layer 2, per 05-MODELS. The first layer changes dimension
    (`node_dim -> hidden`) so there is nothing to add to; from layer 2 the shape is stable.
    """

    def __init__(
        self,
        *,
        node_dim: int,
        edge_dim: int,
        layers: int = 5,
        hidden: int = 300,
        out_dim: int = 256,
        dropout: float = 0.2,
    ) -> None:
        super().__init__()
        if layers < 1:
            raise ValueError(f"layers must be at least 1, got {layers}")
        if not 0.0 <= dropout < 1.0:
            raise ValueError(f"dropout must be in [0, 1), got {dropout}")

        self.node_dim = node_dim
        self.edge_dim = edge_dim
        self.hidden = hidden
        self.out_dim = out_dim
        self.n_layers = layers

        self.convs = nn.ModuleList()
        self.norms = nn.ModuleList()
        # One edge projection per layer. Sharing a single projection across layers would force every
        # layer to read bonds the same way, which defeats the point of depth.
        self.edge_projections = nn.ModuleList()

        for index in range(layers):
            in_dim = node_dim if index == 0 else hidden
            mlp = nn.Sequential(
                nn.Linear(in_dim, hidden),
                nn.BatchNorm1d(hidden),
                nn.ReLU(),
                nn.Linear(hidden, hidden),
            )
            # train_eps lets the layer learn how much to weight a node's own features against its
            # neighbours'. Fixed at 0 it cannot distinguish a node from the sum of its neighbours.
            self.convs.append(GINEConv(nn=mlp, train_eps=True, edge_dim=in_dim))
            self.norms.append(nn.BatchNorm1d(hidden))
            self.edge_projections.append(nn.Linear(edge_dim, in_dim))

        self.dropout = nn.Dropout(dropout)
        self.activation = nn.ReLU()
        # Mean and max pooling are concatenated, so the readout sees twice `hidden`. Mean carries
        # average character, max carries "does this molecule contain X at all" -- which is what
        # substructure-driven endpoints turn on.
        self.readout = nn.Linear(2 * hidden, out_dim)

    def node_states(self, batch: Any) -> torch.Tensor:
        """Per-atom states after message passing, before pooling. `[n_atoms, hidden]`.

        Exposed for the stage-1 masked-atom objective, which must predict a hidden atom's features
        from its neighbourhood. Pooling to one graph vector first would discard exactly the
        per-atom detail that objective asks for.
        """
        return self._propagate(batch)

    def _propagate(self, batch: Any) -> torch.Tensor:
        """The message-passing stack, shared by `forward` and `node_states`."""
        x = batch.x.float()
        edge_index = batch.edge_index
        edge_attr = batch.edge_attr.float()

        if x.shape[1] != self.node_dim:
            raise ValueError(
                f"node feature width {x.shape[1]} does not match the configured {self.node_dim}; "
                f"the featurised layer and the model config disagree"
            )
        if edge_attr.shape[1] != self.edge_dim:
            raise ValueError(
                f"edge feature width {edge_attr.shape[1]} does not match the configured "
                f"{self.edge_dim}; the featurised layer and the model config disagree"
            )

        for index, (conv, norm, project) in enumerate(
            zip(self.convs, self.norms, self.edge_projections, strict=True)
        ):
            residual = x
            x = conv(x, edge_index, project(edge_attr))
            x = norm(x)
            # No activation on the last layer: the readout is linear and an extra ReLU here would
            # throw away every negative component before pooling ever sees it.
            if index < self.n_layers - 1:
                x = self.activation(x)
            x = self.dropout(x)
            if index >= 1:
                x = x + residual

        states: torch.Tensor = x
        return states

    def forward(self, batch: Any) -> torch.Tensor:
        """`batch` is a PyG `Batch`. Returns `[B, out_dim]`."""
        x = self._propagate(batch)
        pooled = torch.cat(
            [global_mean_pool(x, batch.batch), global_max_pool(x, batch.batch)], dim=-1
        )
        embedded: torch.Tensor = self.readout(pooled)
        return embedded
