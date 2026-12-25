"""BiLSTM over SMILES tokens. Output [B, 256] (05-MODELS section 3)."""

from __future__ import annotations

import torch
from torch import nn


class SequenceEncoder(nn.Module):
    """Embedding -> BiLSTM -> masked pooling. The mask matters: padding must not be pooled.

    The readout is the concatenated final forward and backward hidden states, per 05-MODELS section
    3. Getting that right requires care with padding:

    * The forward direction's "final" state must be taken at each sequence's **real** last token, not
      at position 127. With a padded batch the LSTM happily runs over the padding, and reading
      ``output[:, -1]`` would return the state after a run of ``<pad>`` symbols -- the same value for
      every short molecule, which is a slow and almost invisible way to destroy the branch.
    * ``pack_padded_sequence`` solves this properly: the LSTM never sees padding at all, and
      ``h_n`` is the true final state per direction.

    ``<pad>`` is id 0 by construction (`admet.featurisers.vocab` refuses any other arrangement), so
    ``padding_idx=0`` keeps its embedding fixed at zero and out of the gradient.
    """

    def __init__(
        self,
        *,
        vocab_size: int,
        layers: int = 2,
        hidden: int = 256,
        out_dim: int = 256,
        dropout: float = 0.3,
        embedding_dim: int = 128,
    ) -> None:
        super().__init__()
        if vocab_size < 1:
            raise ValueError(f"vocab_size must be positive, got {vocab_size}")
        if layers < 1:
            raise ValueError(f"layers must be at least 1, got {layers}")
        if not 0.0 <= dropout < 1.0:
            raise ValueError(f"dropout must be in [0, 1), got {dropout}")

        self.vocab_size = vocab_size
        self.hidden = hidden
        self.n_layers = layers
        self.out_dim = out_dim

        self.embedding = nn.Embedding(vocab_size, embedding_dim, padding_idx=0)
        self.lstm = nn.LSTM(
            input_size=embedding_dim,
            hidden_size=hidden,
            num_layers=layers,
            bidirectional=True,
            batch_first=True,
            # PyTorch applies dropout between LSTM layers only, so it is meaningless with one layer
            # and warns about it.
            dropout=dropout if layers > 1 else 0.0,
        )
        self.dropout = nn.Dropout(dropout)
        # Final forward state ‖ final backward state.
        self.readout = nn.Linear(2 * hidden, out_dim)

    def forward(self, ids: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        """``ids`` and ``mask`` are ``[B, L]``. Returns ``[B, out_dim]``."""
        if ids.shape != mask.shape:
            raise ValueError(
                f"ids {tuple(ids.shape)} and mask {tuple(mask.shape)} must have the same shape"
            )
        if ids.dim() != 2:
            raise ValueError(f"expected [B, L] token ids, got {tuple(ids.shape)}")

        lengths = mask.sum(dim=1).to(torch.int64)
        # A molecule with no unmasked token would make pack_padded_sequence raise. It should not
        # happen -- every row carries at least <bos> and <eos> -- but a length of 0 here would abort
        # a whole sweep, and clamping costs nothing.
        lengths = lengths.clamp(min=1)

        embedded = self.dropout(self.embedding(ids))

        packed = nn.utils.rnn.pack_padded_sequence(
            embedded,
            lengths.cpu(),
            batch_first=True,
            enforce_sorted=False,
        )
        _, (h_n, _) = self.lstm(packed)

        # h_n is [layers * 2, B, hidden]; the last layer's two directions are the final two rows.
        forward_state = h_n[-2]
        backward_state = h_n[-1]
        pooled = torch.cat([forward_state, backward_state], dim=-1)

        encoded: torch.Tensor = self.readout(self.dropout(pooled))
        return encoded
