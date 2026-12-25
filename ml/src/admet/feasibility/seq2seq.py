"""The retrosynthesis seq2seq model: product SMILES in, reactant SMILES out."""

from __future__ import annotations

from torch import Tensor, nn

from admet.feasibility.decoder import ReactionDecoder
from admet.feasibility.encoder import ReactionEncoder


class RetrosynthesisSeq2Seq(nn.Module):
    """Encoder, bridge, attention decoder, with ONE embedding shared across both.

    The target is a reactant SMILES string. It is never a synthesisability score -- see
    `admet.feasibility.data` and CLAUDE.md section 1.
    """

    def __init__(
        self,
        vocab_size: int,
        *,
        embedding_dim: int = 256,
        hidden_size: int = 512,
        num_layers: int = 3,
        dropout: float = 0.3,
        pad_id: int = 0,
    ) -> None:
        super().__init__()
        self.pad_id = pad_id
        self.vocab_size = vocab_size

        # padding_idx keeps the pad row at zero and un-updated; shared between the two stacks as
        # 13-FEASIBILITY section 5 specifies.
        self.embedding = nn.Embedding(vocab_size, embedding_dim, padding_idx=pad_id)
        self.encoder = ReactionEncoder(
            self.embedding,
            hidden_size=hidden_size,
            num_layers=num_layers,
            dropout=dropout,
            decoder_hidden=hidden_size,
        )
        self.decoder = ReactionDecoder(
            self.embedding,
            vocab_size,
            hidden_size=hidden_size,
            num_layers=num_layers,
            dropout=dropout,
        )

    def encode(
        self, source: Tensor, lengths: Tensor
    ) -> tuple[Tensor, tuple[Tensor, Tensor], Tensor]:
        states, initial = self.encoder(source, lengths)
        return states, initial, source != self.pad_id

    def forward(self, source: Tensor, lengths: Tensor, target_in: Tensor) -> Tensor:
        states, initial, mask = self.encode(source, lengths)
        logits: Tensor = self.decoder(target_in, initial, states, mask)
        return logits

    @property
    def parameter_count(self) -> int:
        return sum(p.numel() for p in self.parameters())


__all__ = ["RetrosynthesisSeq2Seq"]
