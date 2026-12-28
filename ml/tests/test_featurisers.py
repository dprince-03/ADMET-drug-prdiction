"""Known-molecule shapes. One of the three critical phase 1 tests.

Aspirin round-trips to 13 nodes, 26 directed edges, the configured token length and the
configured fingerprint shape. The expected values are read from the featuriser config, so
changing a dimension moves the expectation with it rather than breaking the test spuriously.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from admet.featurisers.descriptors import descriptor_names, featurise_descriptors
from admet.featurisers.fingerprint import featurise_fingerprint, featurise_fingerprint_flat
from admet.featurisers.graph import edge_feature_dim, featurise_graph, node_feature_dim
from admet.featurisers.tokens import encode, tokenise
from admet.featurisers.vocab import DEFAULT_SPECIALS, build_vocab

from .conftest import ASPIRIN_DIRECTED_EDGES, ASPIRIN_HEAVY_ATOMS

CONFIG_DIR = Path(__file__).resolve().parents[1] / "configs"


@pytest.fixture(scope="module")
def featuriser_cfg() -> dict[str, Any]:
    """The real featuriser config. The gate's expectations come from here, not from constants."""
    loaded: dict[str, Any] = yaml.safe_load(
        (CONFIG_DIR / "featuriser" / "default.yaml").read_text()
    )
    return loaded


def test_aspirin_graph_shape(aspirin: str, featuriser_cfg: dict[str, Any]) -> None:
    """13 nodes, 26 directed edges, 9 node features, 4 edge features."""
    graph = featurise_graph(aspirin, config=featuriser_cfg)

    assert graph.x.shape[0] == ASPIRIN_HEAVY_ATOMS
    assert graph.edge_index.shape == (2, ASPIRIN_DIRECTED_EDGES)
    assert graph.edge_attr.shape[0] == ASPIRIN_DIRECTED_EDGES

    # The 9 node and 4 edge features of 05-MODELS section 2 are flattened: the one-hot members
    # (hybridisation, chirality, bond type, stereo) occupy several columns each, so the widths
    # are the featuriser's own, checked against it rather than against a hardcoded 9 and 4.
    assert graph.x.shape[1] == node_feature_dim()
    assert graph.edge_attr.shape[1] == edge_feature_dim()
    assert len(featuriser_cfg["graph"]["node_features"]) == 9
    assert len(featuriser_cfg["graph"]["edge_features"]) == 4


def test_bond_appears_in_both_directions(aspirin: str, featuriser_cfg: dict[str, Any]) -> None:
    """Each bond is stored twice, with identical features in both directions.

    A bond's type does not depend on which end it is read from; if the reverse entry carried
    different features the GNN would see an asymmetric molecule.
    """
    graph = featurise_graph(aspirin, config=featuriser_cfg)
    sources = graph.edge_index[0].tolist()
    targets = graph.edge_index[1].tolist()
    pairs = list(zip(sources, targets, strict=True))

    for index, (i, j) in enumerate(pairs):
        assert (j, i) in pairs, f"edge {i}->{j} has no reverse entry"
        reverse = pairs.index((j, i))
        assert graph.edge_attr[index].tolist() == graph.edge_attr[reverse].tolist()


def test_aspirin_token_length(aspirin: str, featuriser_cfg: dict[str, Any]) -> None:
    """Padded to ``tokens.max_len`` with a mask marking the real tokens."""
    max_len = featuriser_cfg["tokens"]["max_len"]
    tokens = tokenise(aspirin)
    vocab = build_vocab([aspirin], specials=featuriser_cfg["tokens"]["specials"])
    ids, mask = encode(tokens, vocab=vocab, max_len=max_len)

    assert len(ids) == max_len
    assert len(mask) == max_len
    # The real tokens plus <bos> and <eos>; everything after that is padding.
    assert sum(mask) == len(tokens) + 2
    assert all(m == 0 for m in mask[len(tokens) + 2 :])
    assert all(i == vocab["<pad>"] for i in ids[len(tokens) + 2 :])


def test_chlorine_is_one_token() -> None:
    """``Cl`` must not become a chlorine-free carbon followed by an L."""
    assert tokenise("CCl") == ["C", "Cl"]
    assert tokenise("CBr") == ["C", "Br"]
    assert tokenise("[nH]1cccc1") == ["[nH]", "1", "c", "c", "c", "c", "1"]


def test_tokenisation_is_lossless(aspirin: str) -> None:
    """Tokens must reassemble into the input exactly, or a character was silently dropped."""
    assert "".join(tokenise(aspirin)) == aspirin


def test_aspirin_fingerprint_shape(aspirin: str, featuriser_cfg: dict[str, Any]) -> None:
    """Reshaped to ``fingerprint.shape``, whose product equals ``n_bits``."""
    expected = tuple(featuriser_cfg["fingerprint"]["shape"])
    n_bits = featuriser_cfg["fingerprint"]["n_bits"]

    fingerprint = featurise_fingerprint(aspirin, config=featuriser_cfg)
    assert fingerprint.shape == expected
    assert expected[0] * expected[1] * expected[2] == n_bits
    assert fingerprint.max() <= 1, "binary fingerprint expected without count simulation"
    assert fingerprint.sum() > 0, "aspirin must set at least one bit"

    flat = featurise_fingerprint_flat(aspirin, config=featuriser_cfg)
    assert flat.shape == (n_bits,)
    assert int(flat.sum()) == int(fingerprint.sum())


def test_fingerprint_shape_mismatch_is_refused(aspirin: str) -> None:
    """A shape whose product is not n_bits must raise, not silently reshape."""
    with pytest.raises(ValueError, match="drifted apart"):
        featurise_fingerprint(
            aspirin, config={"fingerprint": {"radius": 2, "n_bits": 2048, "shape": [1, 16, 64]}}
        )


def test_descriptors_are_finite_for_aspirin(aspirin: str) -> None:
    """A well-behaved drug-like molecule should produce a complete descriptor vector."""
    values = featurise_descriptors(aspirin)
    assert values.shape == (len(descriptor_names()),)
    assert all(v == v for v in values), "no descriptor should be NaN for aspirin"


def test_descriptor_order_is_stable() -> None:
    """Column order must not depend on RDKit's registry order, which shifts between versions."""
    assert list(descriptor_names()) == sorted(descriptor_names())


@pytest.mark.parametrize("broken", ["not_a_molecule", "C(C", "", "[[["])
def test_unparseable_smiles_raises_rather_than_returning_empty(broken: str) -> None:
    """A broken SMILES must raise. An empty graph would train quietly on nothing."""
    with pytest.raises(ValueError):
        featurise_graph(broken)
    with pytest.raises(ValueError):
        featurise_fingerprint(broken)
    with pytest.raises(ValueError):
        featurise_descriptors(broken)


def test_vocab_reserves_pad_as_zero() -> None:
    """``padding_idx=0`` in the embedding layer depends on this."""
    vocab = build_vocab(["CCO"], specials=list(DEFAULT_SPECIALS))
    assert vocab["<pad>"] == 0
    assert sorted(vocab.values()) == list(range(len(vocab)))


def test_vocab_refuses_pad_not_first() -> None:
    """Silently reordering would make every padded position a real token id."""
    with pytest.raises(ValueError, match="must be first"):
        build_vocab(["CCO"], specials=["<unk>", "<pad>", "<bos>", "<eos>"])
