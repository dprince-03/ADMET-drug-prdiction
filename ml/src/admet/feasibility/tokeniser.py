"""Reaction-aware tokenisation, sharing the regex used for molecules.

Shared deliberately: a product tokenised one way here and another way in ``featurisers.tokens``
would make the two subsystems disagree about what a molecule is.
"""

from __future__ import annotations

from admet.featurisers.tokens import tokenise

#: Separates the components of a multi-reactant side.
COMPONENT_SEPARATOR = "."


def tokenise_reaction(smiles: str) -> list[str]:
    """Tokenise a reaction side, preserving the ``.`` that separates components.

    The separator is a real token, not punctuation to discard: the number of reactants is part
    of what the model must predict, and a decoder that cannot emit ``.`` can only ever propose a
    single-reactant disconnection.
    """
    tokens: list[str] = []
    for index, component in enumerate(smiles.split(COMPONENT_SEPARATOR)):
        if index:
            tokens.append(COMPONENT_SEPARATOR)
        tokens.extend(tokenise(component))
    return tokens


__all__ = ["COMPONENT_SEPARATOR", "tokenise_reaction"]
