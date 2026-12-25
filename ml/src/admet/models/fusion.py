"""Gated fusion over four paths, and the trunk (05-MODELS section 5).

    concat(gnn 256, lstm 256, image 128, descriptors 64) = 704
    gate  = sigmoid(Linear(704 -> 4))       one weight per path
    trunk = Linear(704 -> 512) -> GELU -> Dropout(0.2) -> Linear(512 -> 256) -> GELU

Four paths, not three. The descriptor MLP is gated independently of the image CNN so the gate
heatmap can separate "this endpoint depends on bulk physicochemical properties" from "this endpoint
depends on the drawn structure" (06-EVALUATION section 5). Those are the two most different claims
the analysis can make, and merging them would throw away the comparison the project is built on.

The gate weights are the project's interesting output, not an implementation detail: averaged per
endpoint they answer *which molecular representation does each ADMET property depend on?*, which no
accuracy number can.
"""

from __future__ import annotations

from dataclasses import dataclass

import torch
from torch import nn

#: Path order. Fixed, because the gate column index is written to `gates.parquet` and a reordering
#: would silently relabel every row of the published heatmap.
# `minimol` sits where `gnn` does -- it IS the graph view (ADR-0014), so a fusion config carries
# one or the other, never both. Listed here so the gate can weight it like any other path.
PATHS: tuple[str, ...] = ("gnn", "minimol", "lstm", "cnn", "descriptors")


@dataclass(frozen=True)
class FusionOutput:
    """The trunk embedding plus the gate weights that produced it."""

    embedding: torch.Tensor
    """`[B, out_dim]`."""

    gates: torch.Tensor
    """`[B, n_paths]`, in `PATHS` order. Averaged per endpoint into `results/gates.parquet`."""


class GatedFusion(nn.Module):
    """Scale each path by a learned, input-dependent weight, then run the trunk.

    The gate is computed from the *concatenation* of all paths rather than from each path alone, so
    it can express "use the graph view **because** the descriptors look like this" -- a per-molecule
    routing decision rather than a fixed per-endpoint weighting. A fixed weighting would be a
    learned constant and would make the heatmap trivial.

    Sigmoid, not softmax. Softmax forces the weights to sum to one, which would make the paths
    compete: strengthening one necessarily weakens the others, and an endpoint that genuinely needs
    two views would have to give one up. Sigmoid lets every gate be high, or every gate be low, and
    "this endpoint needs nothing but descriptors" and "this endpoint needs all four" are both
    sayable.
    """

    def __init__(
        self,
        *,
        dims: dict[str, int] | None = None,
        trunk_hidden: int = 512,
        out_dim: int = 256,
        dropout: float = 0.2,
        gate_enabled: bool = True,
    ) -> None:
        super().__init__()
        self.dims = dict(dims or {"gnn": 256, "lstm": 256, "cnn": 128, "descriptors": 64})
        unknown = set(self.dims) - set(PATHS)
        if unknown:
            raise ValueError(f"unknown fusion path(s) {sorted(unknown)}; expected {list(PATHS)}")
        if not self.dims:
            raise ValueError("at least one fusion path is required")

        # Iterated in PATHS order, not dict order, so the concatenation and the gate columns line up
        # regardless of how the config was written.
        self.active = tuple(path for path in PATHS if path in self.dims)
        self.total_dim = sum(self.dims[path] for path in self.active)
        self.out_dim = out_dim
        self.gate_enabled = gate_enabled

        self.gate = nn.Linear(self.total_dim, len(self.active))
        self.trunk = nn.Sequential(
            nn.Linear(self.total_dim, trunk_hidden),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(trunk_hidden, out_dim),
            nn.GELU(),
        )

    def forward(self, features: dict[str, torch.Tensor]) -> FusionOutput:
        """`features` maps path name to `[B, dim]`. Returns the trunk embedding and the gates."""
        missing = [path for path in self.active if path not in features]
        if missing:
            raise ValueError(f"fusion is missing input for path(s) {missing}")

        ordered = [features[path] for path in self.active]
        for path, tensor in zip(self.active, ordered, strict=True):
            if tensor.shape[-1] != self.dims[path]:
                raise ValueError(
                    f"path {path!r} produced {tensor.shape[-1]} features, expected "
                    f"{self.dims[path]}"
                )

        concatenated = torch.cat(ordered, dim=-1)

        if self.gate_enabled:
            weights = torch.sigmoid(self.gate(concatenated))
            # Scale each path's slice by its own weight, then re-concatenate.
            scaled: list[torch.Tensor] = []
            for index, tensor in enumerate(ordered):
                scaled.append(tensor * weights[:, index : index + 1])
            gated = torch.cat(scaled, dim=-1)
        else:
            # The ungated ablation: plain concatenation. Reported as all-ones so `gates.parquet` has
            # the same shape either way and the heatmap script needs no special case.
            weights = torch.ones(
                concatenated.shape[0], len(self.active), device=concatenated.device
            )
            gated = concatenated

        return FusionOutput(embedding=self.trunk(gated), gates=weights)

    def gate_names(self) -> tuple[str, ...]:
        """Column names for `results/gates.parquet`, in the order `forward` emits them."""
        return tuple(f"gate_{path}" for path in self.active)
