"""SMILES -> PyG graph. 9 node features, 4 edge features (05-MODELS section 2).

Aspirin is the gate molecule: 13 nodes and 26 directed edges, because PyG stores each of its 13
bonds as two directed entries. Hydrogens stay implicit.
"""

from __future__ import annotations

from typing import Any

import torch
from rdkit import Chem
from torch_geometric.data import Data

#: Hybridisation states, one-hot. Anything outside the list maps to the final "other" slot rather
#: than raising -- an exotic state is a weak feature, not a reason to lose the molecule.
HYBRIDISATIONS: tuple[str, ...] = ("SP", "SP2", "SP3", "SP3D", "SP3D2", "S", "other")

#: Bond types, one-hot. Aromatic bonds are their own class: RDKit's Kekulised alternative would
#: make an aromatic ring alternate single/double, which is a different graph for the same molecule.
BOND_TYPES: tuple[str, ...] = ("SINGLE", "DOUBLE", "TRIPLE", "AROMATIC", "other")

#: Chirality tags, one-hot, preserved from the canonical SMILES.
CHIRALITIES: tuple[str, ...] = (
    "CHI_UNSPECIFIED",
    "CHI_TETRAHEDRAL_CW",
    "CHI_TETRAHEDRAL_CCW",
    "other",
)

#: Bond stereochemistry, one-hot.
STEREOS: tuple[str, ...] = ("STEREONONE", "STEREOZ", "STEREOE", "STEREOCIS", "STEREOTRANS", "other")

#: Atomic mass is divided by this before use. Descriptor-scale inputs swamp the embedded
#: categoricals otherwise; iodine at 127 would dominate a feature vector whose other entries are
#: small integers.
MASS_SCALE = 100.0


def _one_hot(value: str, categories: tuple[str, ...]) -> list[float]:
    """One-hot with a trailing catch-all. Never raises on an unseen value."""
    vector = [0.0] * len(categories)
    try:
        vector[categories.index(value)] = 1.0
    except ValueError:
        vector[-1] = 1.0
    return vector


def node_feature_dim() -> int:
    """Width of one atom's feature vector. The model reads its input dim from here, not a constant."""
    # 4 scalars (atomic_num, degree, formal_charge, total_num_hs) + 2 flags (aromatic, in_ring)
    # + 1 scaled mass + the two one-hots.
    return 7 + len(HYBRIDISATIONS) + len(CHIRALITIES)


def edge_feature_dim() -> int:
    """Width of one bond's feature vector."""
    # 2 flags (conjugated, in_ring) + the two one-hots.
    return 2 + len(BOND_TYPES) + len(STEREOS)


def _atom_features(atom: Chem.Atom) -> list[float]:
    """The 9 node features of 05-MODELS section 2, flattened.

    `atomic_num` is kept as a scalar for the embedding layer to look up rather than one-hot
    encoded: roughly twelve elements survive cleaning, so a one-hot would spend most of its width
    on zeros while an embedding learns a dense representation per element.
    """
    return [
        float(atom.GetAtomicNum()),
        float(atom.GetDegree()),
        float(atom.GetFormalCharge()),
        float(atom.GetTotalNumHs()),
        float(atom.GetIsAromatic()),
        float(atom.IsInRing()),
        float(atom.GetMass()) / MASS_SCALE,
        *_one_hot(str(atom.GetHybridization()), HYBRIDISATIONS),
        *_one_hot(str(atom.GetChiralTag()), CHIRALITIES),
    ]


def _bond_features(bond: Chem.Bond) -> list[float]:
    """The 4 edge features of 05-MODELS section 2, flattened."""
    return [
        float(bond.GetIsConjugated()),
        float(bond.IsInRing()),
        *_one_hot(str(bond.GetBondType()), BOND_TYPES),
        *_one_hot(str(bond.GetStereo()), STEREOS),
    ]


def featurise_graph(smiles: str, *, config: object = None) -> Data:
    """Build one molecular graph. Raises on an unparseable SMILES; never returns an empty graph.

    ``config`` is accepted for interface symmetry with the other featurisers and to carry future
    options; the two settings that exist today (``undirected_as_bidirectional``,
    ``explicit_hydrogens``) are read from it when present.
    """
    explicit_hydrogens = False
    bidirectional = True
    if config is not None:
        graph_cfg = (
            config.get("graph", config)
            if isinstance(config, dict)
            else getattr(config, "graph", config)
        )
        if graph_cfg is not None:

            def getter(key: str, default: Any) -> Any:
                if isinstance(graph_cfg, dict):
                    return graph_cfg.get(key, default)
                return getattr(graph_cfg, key, default)

            explicit_hydrogens = bool(getter("explicit_hydrogens", False))
            bidirectional = bool(getter("undirected_as_bidirectional", True))

    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError(f"unparseable SMILES: {smiles!r}")
    if explicit_hydrogens:
        mol = Chem.AddHs(mol)

    if mol.GetNumAtoms() == 0:
        raise ValueError(f"SMILES parsed to an empty graph: {smiles!r}")

    x = torch.tensor([_atom_features(a) for a in mol.GetAtoms()], dtype=torch.float)

    sources: list[int] = []
    targets: list[int] = []
    edge_attributes: list[list[float]] = []
    for bond in mol.GetBonds():
        i, j = bond.GetBeginAtomIdx(), bond.GetEndAtomIdx()
        features = _bond_features(bond)
        sources.append(i)
        targets.append(j)
        edge_attributes.append(features)
        if bidirectional:
            # The reverse entry carries the SAME features: a bond's type and stereochemistry do
            # not depend on which end you read it from. Message passing needs both directions for
            # information to flow either way along the bond.
            sources.append(j)
            targets.append(i)
            edge_attributes.append(features)

    if edge_attributes:
        edge_index = torch.tensor([sources, targets], dtype=torch.long)
        edge_attr = torch.tensor(edge_attributes, dtype=torch.float)
    else:
        # A single-atom molecule has no bonds. Empty tensors of the right shape keep the batch
        # collation working instead of failing on a dimension mismatch.
        edge_index = torch.empty((2, 0), dtype=torch.long)
        edge_attr = torch.empty((0, edge_feature_dim()), dtype=torch.float)

    return Data(x=x, edge_index=edge_index, edge_attr=edge_attr, smiles=smiles)


def graph_to_dict(data: Data) -> dict[str, Any]:
    """Flatten a graph to plain tensors for storage, so the featurised layer holds no PyG classes.

    Storing a pickled ``Data`` object ties the features on disk to the installed PyG version; a
    dict of tensors survives an upgrade.
    """
    return {
        "x": data.x,
        "edge_index": data.edge_index,
        "edge_attr": data.edge_attr,
        "smiles": data.smiles,
    }


def graph_from_dict(payload: dict[str, Any]) -> Data:
    """Rebuild a graph from :func:`graph_to_dict` output."""
    return Data(
        x=payload["x"],
        edge_index=payload["edge_index"],
        edge_attr=payload["edge_attr"],
        smiles=payload.get("smiles"),
    )
