"""SMILES randomisation (21-STRATEGY section 4).

One molecule has many valid SMILES strings -- aspirin can be written a dozen ways, all describing
the same structure. Training only on the canonical form throws that away, and on a 640-row endpoint
that is a meaningful amount of discarded signal.

Used at both stages:

* stage-1, generated on the fly, so the corpus effectively multiplies;
* stage-2, re-randomised each epoch, so 640 rows become 6,400 distinct training strings;
* inference, as test-time augmentation over several variants, averaged.

It does **not** apply to the GNN -- a graph has no ordering to randomise -- and it is not what the
CNN uses either; that branch augments by re-rendering. This module is the sequence branch's.
"""

from __future__ import annotations

import logging

from rdkit import Chem

logger = logging.getLogger(__name__)

#: Variants averaged at inference, per 21-STRATEGY section 4.
TTA_VARIANTS = 5


def randomise_smiles(smiles: str, *, seed: int | None = None) -> str:
    """One valid, non-canonical SMILES for the same molecule.

    Returns the input unchanged if it cannot be parsed. A cleaned dataset should contain nothing
    unparseable, but augmentation runs inside the training loop, where raising would abort a sweep
    over a single bad row rather than simply declining to augment it.

    `seed` makes the choice reproducible. RDKit's randomisation draws from the global random
    stream, so without it an augmented run is not reproducible from its own config, which R-1
    requires.
    """
    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None:
        logger.warning("could not parse for augmentation, using as-is: %r", smiles)
        return smiles

    if seed is not None:
        # Rotating the atom ordering explicitly, rather than relying on the global stream, so the
        # same (molecule, seed) always gives the same string.
        order = list(range(molecule.GetNumAtoms()))
        if not order:
            return smiles
        pivot = seed % len(order)
        molecule = Chem.RenumberAtoms(molecule, order[pivot:] + order[:pivot])
        return str(Chem.MolToSmiles(molecule, canonical=False))

    return str(Chem.MolToSmiles(molecule, doRandom=True, canonical=False))


def augmentations(smiles: str, *, count: int = TTA_VARIANTS) -> list[str]:
    """`count` distinct variants where the molecule allows, the canonical form first.

    The canonical form leads so that a caller averaging over the list always includes the string
    the model was evaluated on elsewhere. Small or highly symmetric molecules have fewer than
    `count` distinct forms, so the list may be shorter -- deduplicated rather than padded with
    repeats, which would silently weight one form more heavily in the average.
    """
    if count < 1:
        raise ValueError(f"count must be positive, got {count}")

    molecule = Chem.MolFromSmiles(smiles)
    if molecule is None:
        return [smiles]

    seen = [str(Chem.MolToSmiles(molecule))]
    # Bounded: a symmetric molecule can have very few distinct forms, and an unbounded loop
    # looking for `count` of them would not terminate.
    for seed in range(count * 4):
        if len(seen) >= count:
            break
        variant = randomise_smiles(smiles, seed=seed)
        if variant not in seen:
            seen.append(variant)
    return seen


def is_same_molecule(left: str, right: str) -> bool:
    """Whether two SMILES describe the same structure, by canonical form.

    The property every augmentation must satisfy. Used in the tests, and worth having in the
    library: an augmentation that quietly changed the molecule would be undetectable in training
    and would corrupt every label it touched.
    """
    first = Chem.MolFromSmiles(left)
    second = Chem.MolFromSmiles(right)
    if first is None or second is None:
        return False
    return bool(Chem.MolToSmiles(first) == Chem.MolToSmiles(second))


__all__ = ["TTA_VARIANTS", "augmentations", "is_same_molecule", "randomise_smiles"]
