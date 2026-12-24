"""SMILES -> PyG graph. 9 node features, 4 edge features (05-MODELS section 2).

Aspirin is the gate molecule: 13 nodes and 26 directed edges, because PyG stores each of its 13
bonds as two directed entries. Hydrogens stay implicit.
"""

from __future__ import annotations

from torch_geometric.data import Data


def featurise_graph(smiles: str, *, config: object) -> Data:
    """Build one molecular graph. Raises on an unparseable SMILES; never returns an empty graph."""
    raise NotImplementedError
