"""Token vocabulary, built from the training split only.

This is a leak guard, not a convenience. A vocabulary built over the full dataset encodes which
symbols appear in test, which is test-set structure leaking into the model's input space -- the
same class of silent error as fitting a scaler before splitting (CLAUDE.md section 6). An unseen
symbol at test time maps to <unk>, which is the honest outcome.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from pathlib import Path

from admet.featurisers.tokens import PAD_TOKEN, UNK_TOKEN, tokenise

logger = logging.getLogger(__name__)

#: The specials, in the order they take ids 0..3. <pad> must be id 0 so a zero-filled tensor is
#: valid padding and `padding_idx=0` works in the embedding layer without further bookkeeping.
DEFAULT_SPECIALS: tuple[str, ...] = (PAD_TOKEN, UNK_TOKEN, "<bos>", "<eos>")


def build_vocab(
    train_smiles: list[str],
    *,
    specials: list[str] | tuple[str, ...] = DEFAULT_SPECIALS,
    min_frequency: int = 1,
) -> dict[str, int]:
    """Build a vocabulary from training SMILES alone.

    Tokens are assigned ids by descending frequency, ties broken alphabetically, so the mapping is
    reproducible from the same training fold regardless of row order -- a run is only reproducible
    if its vocabulary is.
    """
    if PAD_TOKEN not in specials or UNK_TOKEN not in specials:
        raise ValueError(f"specials must include {PAD_TOKEN!r} and {UNK_TOKEN!r}, got {specials}")
    if specials[0] != PAD_TOKEN:
        raise ValueError(
            f"{PAD_TOKEN!r} must be first so it takes id 0 and padding_idx=0 is valid; "
            f"got {specials[0]!r}"
        )

    counts: Counter[str] = Counter()
    for smiles in train_smiles:
        counts.update(tokenise(smiles))

    vocab: dict[str, int] = {token: index for index, token in enumerate(specials)}
    for token, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if count < min_frequency or token in vocab:
            continue
        vocab[token] = len(vocab)

    logger.info(
        "vocabulary: %d tokens from %d training molecules (%d distinct, min_frequency=%d)",
        len(vocab),
        len(train_smiles),
        len(counts),
        min_frequency,
    )
    return vocab


def save_vocab(vocab: dict[str, int], path: Path) -> None:
    """Persist alongside the features, so serving reuses the exact training vocabulary.

    A model served with a different vocabulary is reading different input symbols than it was
    trained on and will be confidently, silently wrong (R-13).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(vocab, indent=1, sort_keys=False), encoding="utf-8")


def load_vocab(path: Path) -> dict[str, int]:
    """Read a saved vocabulary, checking the invariants the encoder relies on."""
    vocab: dict[str, int] = json.loads(path.read_text(encoding="utf-8"))
    if vocab.get(PAD_TOKEN) != 0:
        raise ValueError(f"{path}: {PAD_TOKEN!r} must map to id 0, got {vocab.get(PAD_TOKEN)!r}")
    if UNK_TOKEN not in vocab:
        raise ValueError(f"{path}: vocabulary has no {UNK_TOKEN!r}")
    if sorted(vocab.values()) != list(range(len(vocab))):
        raise ValueError(f"{path}: ids are not a contiguous range from 0")
    return vocab
