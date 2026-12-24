"""LightningModule for the retrosynthesis seq2seq.

The one job in this project that can exceed the 4 GB VRAM budget. Reduce batch size and use
gradient accumulation rather than treating the card as insufficient (09 section 9).
"""

from __future__ import annotations

import lightning as L


class RetroLitModule(L.LightningModule):
    def __init__(self, **config: object) -> None:
        raise NotImplementedError
