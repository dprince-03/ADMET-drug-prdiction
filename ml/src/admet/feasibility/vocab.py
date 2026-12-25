"""Shared encoder/decoder vocabulary, built from the training split only.

Built from train only for the same reason scalers are fitted on train only (CLAUDE.md section 6):
a symbol that appears for the first time in test must be an unknown token at inference, not a
token the model was quietly given an embedding for.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from admet.feasibility.tokeniser import tokenise_reaction

PAD, BOS, EOS, UNK = "<pad>", "<bos>", "<eos>", "<unk>"
SPECIALS = (PAD, BOS, EOS, UNK)


@dataclass(frozen=True)
class ReactionVocab:
    """Token <-> id, shared between encoder and decoder."""

    tokens: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.tokens[: len(SPECIALS)] != SPECIALS:
            raise ValueError(f"the first {len(SPECIALS)} tokens must be {SPECIALS}")

    @property
    def index(self) -> dict[str, int]:
        return {token: position for position, token in enumerate(self.tokens)}

    def __len__(self) -> int:
        return len(self.tokens)

    @property
    def pad_id(self) -> int:
        return 0

    @property
    def bos_id(self) -> int:
        return 1

    @property
    def eos_id(self) -> int:
        return 2

    @property
    def unk_id(self) -> int:
        return 3

    def encode(self, smiles: str, *, add_special: bool = True) -> list[int]:
        lookup = self.index
        ids = [lookup.get(token, self.unk_id) for token in tokenise_reaction(smiles)]
        return [self.bos_id, *ids, self.eos_id] if add_special else ids

    def decode(self, ids: Iterable[int]) -> str:
        """Ids back to a SMILES string, stopping at the first <eos>.

        Special tokens are dropped rather than rendered: a string containing "<pad>" is not a
        molecule and would fail RDKit parsing for a reason that has nothing to do with chemistry.
        """
        out: list[str] = []
        for token_id in ids:
            if token_id == self.eos_id:
                break
            if token_id in (self.pad_id, self.bos_id):
                continue
            token = self.tokens[token_id] if 0 <= token_id < len(self.tokens) else UNK
            if token != UNK:
                out.append(token)
        return "".join(out)

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(list(self.tokens), indent=1), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> ReactionVocab:
        return cls(tokens=tuple(json.loads(Path(path).read_text(encoding="utf-8"))))


def build_vocab(strings: Iterable[str], *, min_count: int = 1) -> ReactionVocab:
    """Count tokens over the TRAINING strings and order them by frequency.

    Frequency order is not cosmetic: it keeps ids stable under a change of `min_count`, so a
    checkpoint's embedding rows still mean what they meant.
    """
    counts: Counter[str] = Counter()
    for string in strings:
        counts.update(tokenise_reaction(string))

    kept = [
        token
        for token, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        if count >= min_count and token not in SPECIALS
    ]
    return ReactionVocab(tokens=(*SPECIALS, *kept))


__all__ = ["BOS", "EOS", "PAD", "SPECIALS", "UNK", "ReactionVocab", "build_vocab"]
