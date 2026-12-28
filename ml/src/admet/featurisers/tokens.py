"""Chemistry-aware SMILES tokenisation.

A character-level split would turn ``Cl`` into a chlorine-free carbon followed by an L, so the
regex treats ``Cl``, ``Br``, bracketed atoms and ring digits as single tokens.
"""

from __future__ import annotations

import re

#: The tokenisation regex from Schwaller et al.'s Molecular Transformer, which is the de facto
#: standard for SMILES and is used unchanged so tokenisation is comparable with published work.
#:
#: Order inside the alternation is load-bearing. ``Cl`` and ``Br`` precede the single-letter
#: organic subset, so chlorine is one token rather than a carbon followed by an L. ``%\d{2}``
#: precedes the bare digit so a two-digit ring closure stays one token.
SMILES_TOKEN_PATTERN = re.compile(
    r"(\[[^\]]+]|Br?|Cl?|N|O|S|P|F|I|b|c|n|o|s|p"
    r"|\(|\)|\.|=|#|-|\+|\\|/|:|~|@|\?|>|\*|\$|%\d{2}|\d)"
)

PAD_TOKEN = "<pad>"
UNK_TOKEN = "<unk>"
BOS_TOKEN = "<bos>"
EOS_TOKEN = "<eos>"


def tokenise(smiles: str) -> list[str]:
    """Split a canonical SMILES into chemistry-aware tokens.

    Raises if the tokens do not reassemble into the input. A silent mismatch means the regex
    dropped a character, and a model trained on quietly truncated strings is being fed a
    different molecule than the label describes.
    """
    tokens = SMILES_TOKEN_PATTERN.findall(smiles)
    reassembled = "".join(tokens)
    if reassembled != smiles:
        raise ValueError(
            f"tokenisation lost characters: {smiles!r} -> {reassembled!r}. "
            f"An unhandled symbol is present; extend SMILES_TOKEN_PATTERN rather than ignoring it."
        )
    return tokens


def encode(
    tokens: list[str],
    *,
    vocab: dict[str, int],
    max_len: int,
    add_special: bool = True,
) -> tuple[list[int], list[int]]:
    """Map tokens to ids and build the attention mask. Returns (ids, mask).

    The mask is 1 on real tokens and 0 on padding, so the BiLSTM can be packed and the padding
    contributes nothing to the representation. Without it, a short molecule's embedding would be
    dominated by however many pad symbols followed it.
    """
    if max_len <= 0:
        raise ValueError(f"max_len must be positive, got {max_len}")
    for required in (PAD_TOKEN, UNK_TOKEN):
        if required not in vocab:
            raise ValueError(f"vocab is missing the required special token {required!r}")

    body = list(tokens)
    if add_special:
        if BOS_TOKEN not in vocab or EOS_TOKEN not in vocab:
            raise ValueError("add_special requires <bos> and <eos> in the vocab")
        # Truncate the body first so the sequence always ends with <eos>; truncating afterwards
        # would cut the marker off exactly on the molecules that need it most.
        body = body[: max_len - 2]
        body = [BOS_TOKEN, *body, EOS_TOKEN]
    else:
        body = body[:max_len]

    unknown = vocab[UNK_TOKEN]
    ids = [vocab.get(token, unknown) for token in body]
    mask = [1] * len(ids)

    padding = max_len - len(ids)
    if padding > 0:
        ids.extend([vocab[PAD_TOKEN]] * padding)
        mask.extend([0] * padding)

    return ids, mask


def would_truncate(tokens: list[str], *, max_len: int, add_special: bool = True) -> bool:
    """Whether encoding would discard tokens. Counted per dataset and logged, per the config.

    Truncation is rare on these endpoints; a sudden rise in the count means a dataset changed
    shape, which is worth noticing before it shows up as a mysterious drop in a metric.
    """
    budget = max_len - 2 if add_special else max_len
    return len(tokens) > budget
