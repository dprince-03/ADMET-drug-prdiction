"""CNN over rendered 2D depictions, plus the descriptor MLP (05-MODELS section 4, ADR-0014).

Two independent paths, deliberately not merged inside this module:

* `ImageEncoder` -> 128, from a 224x224 greyscale depiction.
* `DescriptorEncoder` -> 64, from the standardised RDKit descriptors.

They stay separate all the way into the fusion gate so the gate heatmap can distinguish "this
endpoint depends on bulk physicochemical properties" from "this endpoint depends on the drawn
structure". Collapsing them into one branch output, as the superseded design did, makes the most
informative column of that heatmap unreadable -- and the descriptor path is the one carrying most of
the signal, since logP, TPSA and rotatable bonds are why the XGBoost control is hard to beat.
"""

from __future__ import annotations

import torch
from torch import nn


class ImageEncoder(nn.Module):
    """Four conv blocks over a rendered depiction. Output [B, 128].

    Global average pooling rather than a flatten: it makes the readout independent of the input
    resolution, so changing `image_size` in config does not silently require a different Linear.
    """

    def __init__(
        self,
        *,
        in_channels: int = 1,
        channels: tuple[int, ...] = (32, 64, 128, 128),
        out_dim: int = 128,
        dropout: float = 0.2,
    ) -> None:
        super().__init__()
        if not channels:
            raise ValueError("at least one conv block is required")
        if not 0.0 <= dropout < 1.0:
            raise ValueError(f"dropout must be in [0, 1), got {dropout}")

        self.in_channels = in_channels
        self.out_dim = out_dim

        blocks: list[nn.Module] = []
        previous = in_channels
        for width in channels:
            blocks.extend(
                [
                    nn.Conv2d(previous, width, kernel_size=3, padding=1),
                    nn.BatchNorm2d(width),
                    nn.ReLU(),
                    nn.MaxPool2d(2),
                ]
            )
            previous = width
        self.features = nn.Sequential(*blocks)
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.dropout = nn.Dropout(dropout)
        self.readout = nn.Linear(previous, out_dim)

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        """`images` is `[B, C, H, W]`, uint8 or float. Returns `[B, out_dim]`."""
        if images.dim() != 4:
            raise ValueError(f"expected [B, C, H, W] images, got {tuple(images.shape)}")
        if images.shape[1] != self.in_channels:
            raise ValueError(f"expected {self.in_channels} channel(s), got {images.shape[1]}")

        x = images.float()
        # Scaled here rather than on disk: uint8 storage is a quarter the size of float32, which
        # over ~90,000 molecules is 4.5 GB instead of 18 GB.
        if x.max() > 1.0:
            x = x / 255.0

        x = self.features(x)
        x = self.pool(x).flatten(1)
        encoded: torch.Tensor = self.readout(self.dropout(x))
        return encoded


class DescriptorEncoder(nn.Module):
    """MLP over the standardised RDKit descriptors. Output [B, 64].

    Its own path into fusion. This is the least redundant signal in the model: global
    physicochemical properties that the GNN cannot easily derive from local message passing.
    """

    def __init__(
        self,
        *,
        in_dim: int,
        hidden: int = 128,
        out_dim: int = 64,
        dropout: float = 0.2,
    ) -> None:
        super().__init__()
        if in_dim < 1:
            raise ValueError(f"in_dim must be positive, got {in_dim}")

        self.in_dim = in_dim
        self.out_dim = out_dim
        self.net = nn.Sequential(
            nn.Linear(in_dim, hidden),
            nn.BatchNorm1d(hidden),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden, out_dim),
        )

    def forward(self, descriptors: torch.Tensor) -> torch.Tensor:
        """`descriptors` is `[B, in_dim]`, already standardised on the train fold."""
        if descriptors.shape[-1] != self.in_dim:
            raise ValueError(
                f"descriptor encoder expected {self.in_dim} features, got {descriptors.shape[-1]}; "
                f"the featurised layer and the model config disagree about column selection"
            )
        encoded: torch.Tensor = self.net(descriptors.float())
        return encoded


class FingerprintMLP(nn.Module):
    """The `dnn` ablation configuration: an MLP on the same features XGBoost sees.

    Not part of the fusion model. It exists to answer one question the control cannot
    (06-EVALUATION section 4a): XGBoost says whether deep learning helps at all, and this says
    whether *graph structure* helps. If the GNN cannot beat an MLP fed the identical fingerprint and
    descriptors, message passing contributed nothing -- which is worth learning in phase 3 rather
    than in the write-up.
    """

    def __init__(
        self,
        *,
        in_dim: int,
        hidden: tuple[int, ...] = (512, 256),
        out_dim: int = 256,
        dropout: float = 0.2,
    ) -> None:
        super().__init__()
        if in_dim < 1:
            raise ValueError(f"in_dim must be positive, got {in_dim}")

        self.in_dim = in_dim
        self.out_dim = out_dim

        layers: list[nn.Module] = []
        previous = in_dim
        for width in hidden:
            layers.extend(
                [
                    nn.Linear(previous, width),
                    nn.BatchNorm1d(width),
                    nn.ReLU(),
                    nn.Dropout(dropout),
                ]
            )
            previous = width
        layers.append(nn.Linear(previous, out_dim))
        self.net = nn.Sequential(*layers)

    def forward(self, features: torch.Tensor) -> torch.Tensor:
        if features.shape[-1] != self.in_dim:
            raise ValueError(
                f"fingerprint MLP expected {self.in_dim} features, got {features.shape[-1]}"
            )
        encoded: torch.Tensor = self.net(features.float())
        return encoded
