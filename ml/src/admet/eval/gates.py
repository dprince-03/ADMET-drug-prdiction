"""The phase gates, as executable checks rather than prose.

Phase 1: aspirin round-trips to the configured shapes; no InChIKey in both train and test for any
of the 22 datasets; the drop log exists and each dataset's drop count is explainable.

A gate that cannot fail is not a gate, so these return findings rather than logging and continuing.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from admet.data.splits import inchikey_overlap
from admet.featurisers.fingerprint import featurise_fingerprint
from admet.featurisers.graph import edge_feature_dim, featurise_graph, node_feature_dim
from admet.featurisers.tokens import encode, tokenise
from admet.featurisers.vocab import DEFAULT_SPECIALS, build_vocab

logger = logging.getLogger(__name__)

#: The gate molecule. Aspirin is small enough to verify by hand and has an aromatic ring, an
#: ester and a carboxylic acid, so it exercises aromaticity, ring membership and bond typing.
ASPIRIN = "CC(=O)OC1=CC=CC=C1C(=O)O"
ASPIRIN_HEAVY_ATOMS = 13
ASPIRIN_BONDS = 13


@dataclass(frozen=True)
class GateResult:
    name: str
    passed: bool
    detail: str


def _get(config: Any, key: str, default: Any = None) -> Any:
    if isinstance(config, dict):
        return config.get(key, default)
    return getattr(config, key, default)


def check_aspirin_shapes(featuriser_cfg: Any) -> list[GateResult]:
    """Aspirin round-trips to 13 nodes, 26 directed edges, the token length and the fp shape.

    Expectations come from the config, so changing a dimension there moves the gate with it --
    the alternative is a gate that has to be edited whenever the model changes, which is a gate
    nobody trusts.
    """
    results: list[GateResult] = []

    graph = featurise_graph(ASPIRIN, config=featuriser_cfg)
    nodes = int(graph.x.shape[0])
    edges = int(graph.edge_index.shape[1])
    bidirectional = bool(
        _get(_get(featuriser_cfg, "graph", None), "undirected_as_bidirectional", True)
    )
    expected_edges = ASPIRIN_BONDS * (2 if bidirectional else 1)

    results.append(
        GateResult(
            "aspirin_nodes",
            nodes == ASPIRIN_HEAVY_ATOMS,
            f"{nodes} nodes (expected {ASPIRIN_HEAVY_ATOMS} heavy atoms, Hs implicit)",
        )
    )
    results.append(
        GateResult(
            "aspirin_directed_edges",
            edges == expected_edges,
            f"{edges} directed edges (expected {ASPIRIN_BONDS} bonds x "
            f"{2 if bidirectional else 1})",
        )
    )
    results.append(
        GateResult(
            "aspirin_feature_widths",
            int(graph.x.shape[1]) == node_feature_dim()
            and int(graph.edge_attr.shape[1]) == edge_feature_dim(),
            f"node width {int(graph.x.shape[1])}=={node_feature_dim()}, "
            f"edge width {int(graph.edge_attr.shape[1])}=={edge_feature_dim()}",
        )
    )

    tokens_cfg = _get(featuriser_cfg, "tokens", None)
    max_len = int(_get(tokens_cfg, "max_len", 128))
    specials = list(_get(tokens_cfg, "specials", DEFAULT_SPECIALS))
    tokens = tokenise(ASPIRIN)
    ids, mask = encode(tokens, vocab=build_vocab([ASPIRIN], specials=specials), max_len=max_len)
    results.append(
        GateResult(
            "aspirin_token_length",
            len(ids) == max_len and len(mask) == max_len and sum(mask) == len(tokens) + 2,
            f"{len(ids)} ids (expected {max_len}), {sum(mask)} unmasked "
            f"(expected {len(tokens)} tokens + bos/eos)",
        )
    )

    fp_cfg = _get(featuriser_cfg, "fingerprint", None)
    expected_shape = tuple(int(v) for v in _get(fp_cfg, "shape", (1, 32, 64)))
    n_bits = int(_get(fp_cfg, "n_bits", 2048))
    fingerprint = featurise_fingerprint(ASPIRIN, config=featuriser_cfg)
    results.append(
        GateResult(
            "aspirin_fingerprint_shape",
            tuple(fingerprint.shape) == expected_shape and int(np.prod(expected_shape)) == n_bits,
            f"shape {tuple(fingerprint.shape)} (expected {expected_shape}, "
            f"product {int(np.prod(expected_shape))} == n_bits {n_bits})",
        )
    )
    return results


def check_no_leakage(processed_dir: Path, *, expected_datasets: int = 22) -> list[GateResult]:
    """No InChIKey appears in both train_val and test, for every processed endpoint."""
    files = sorted(processed_dir.glob("*.parquet"))
    results = [
        GateResult(
            "processed_endpoints_present",
            len(files) == expected_datasets,
            f"{len(files)} processed parquet file(s) (expected {expected_datasets})",
        )
    ]

    offenders: list[str] = []
    for path in files:
        frame = pd.read_parquet(path, columns=["inchikey", "split"])
        overlap = inchikey_overlap(
            frame[frame["split"] == "train_val"], frame[frame["split"] == "test"]
        )
        if overlap:
            offenders.append(f"{path.stem} ({len(overlap)})")

    results.append(
        GateResult(
            "no_inchikey_across_splits",
            not offenders,
            "no overlap in any endpoint" if not offenders else f"overlap in {', '.join(offenders)}",
        )
    )
    return results


def check_drop_log(drop_log: Path, *, reports: list[Any] | None = None) -> list[GateResult]:
    """The drop log exists and every drop carries a reason.

    "Explainable" means each drop names a reason and the per-dataset arithmetic closes, not that
    the count is small. A pipeline that drops 200 rows for a stated reason has passed this gate;
    one that drops 3 for no stated reason has not.
    """
    results: list[GateResult] = []
    exists = drop_log.is_file()
    results.append(GateResult("drop_log_exists", exists, str(drop_log)))
    if not exists:
        return results

    frame = pd.read_csv(drop_log, dtype=str, keep_default_na=False)
    blank = int((frame["reason"].str.strip() == "").sum()) if "reason" in frame else len(frame)
    results.append(
        GateResult(
            "every_drop_has_a_reason",
            blank == 0,
            f"{len(frame)} drop(s) across {frame['dataset'].nunique() if len(frame) else 0} "
            f"dataset(s), {blank} without a reason",
        )
    )

    if reports:
        unreconciled = [r.dataset for r in reports if not r.reconciles()]
        results.append(
            GateResult(
                "row_arithmetic_reconciles",
                not unreconciled,
                "raw == cleaned + dropped + merged for every endpoint"
                if not unreconciled
                else f"does not reconcile for {', '.join(unreconciled)}",
            )
        )
    return results


def gate_phase_one(
    *,
    config: object,
    processed_dir: Path | None = None,
    drop_log: Path | None = None,
    expected_datasets: int = 22,
    reports: list[Any] | None = None,
) -> list[GateResult]:
    """Run every phase 1 gate check and return all results, passing and failing alike."""
    featuriser_cfg = _get(config, "featuriser", config)
    results = check_aspirin_shapes(featuriser_cfg)

    if processed_dir is not None:
        results.extend(check_no_leakage(processed_dir, expected_datasets=expected_datasets))
    if drop_log is not None:
        results.extend(check_drop_log(drop_log, reports=reports))

    return results


def format_results(results: list[GateResult]) -> str:
    """A fixed-width report. Printed by `admet data gate`."""
    width = max((len(r.name) for r in results), default=0)
    lines = [f"{'PASS' if r.passed else 'FAIL'}  {r.name:<{width}}  {r.detail}" for r in results]
    failed = sum(1 for r in results if not r.passed)
    lines.append("")
    lines.append(
        f"{len(results) - failed}/{len(results)} checks passed"
        + ("" if not failed else f" -- {failed} FAILED")
    )
    return "\n".join(lines)
