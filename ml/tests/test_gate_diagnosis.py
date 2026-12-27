"""Classifying what a gate is doing, rather than scoring it pass/fail.

The guard collapses five different behaviours into one failure. Only one of them is a bug, and
these pin the distinctions apart -- in particular NARROW (routing over a narrow band, failed by
the guard while working) against PINNED (genuinely near-constant), which are the two the guard
cannot tell apart and which have nothing in common as problems.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "gate_diagnosis.py"
_RECORD = Path(__file__).resolve().parents[1] / "results/ablation_fusion_all_scratch.parquet"
WARMUP_EPOCHS = 5


def _load():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("gate_diagnosis", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["gate_diagnosis"] = module
    spec.loader.exec_module(module)
    return module


def test_exactly_one_half_everywhere_is_held_not_pinned() -> None:
    """The warmup hold pins every gate at exactly 0.5. That is not a collapsed gate; it is the
    initialisation, held there on purpose, and it must not be reported as degeneracy."""
    gd = _load()
    assert gd.classify(0.5, 0.5, 0.5, 0.0, 0.0) == "HELD"


def test_a_constant_at_an_extreme_is_pinned() -> None:
    gd = _load()
    assert gd.classify(0.992, 1.0, 1.0, 0.999, 0.0) == "PINNED OPEN"
    assert gd.classify(0.0, 0.0, 0.01, 0.0, 0.999) == "PINNED SHUT"


def test_narrow_but_routing_is_not_pinned() -> None:
    """THE DISTINCTION THE GUARD CANNOT MAKE. Spread under 0.15, so the guard fails it -- but the
    quantiles are distinct and interior, so it is still distinguishing molecules. Being failed for
    routing over a narrow band is not the same failure as having stopped routing."""
    gd = _load()
    assert gd.classify(0.40, 0.46, 0.52, 0.0, 0.0) == "NARROW"


def test_routing_while_shutting_most_molecules_is_not_degenerate() -> None:
    """Wide spread, clear routing, but the branch is off for most molecules. The guard fails this
    on frac_shut. It is the gate deciding a branch is not needed -- which may be correct."""
    gd = _load()
    assert gd.classify(0.02, 0.10, 0.44, 0.006, 0.508) == "MOSTLY SHUT"


def test_a_healthy_gate_is_routing() -> None:
    gd = _load()
    assert gd.classify(0.08, 0.73, 0.99, 0.354, 0.124) == "ROUTING"


def test_held_is_checked_before_pinned() -> None:
    """Order matters. A gate at exactly 0.5 has spread 0.0 and would otherwise fall through to
    NARROW, hiding the one genuine bug inside the category of non-bugs."""
    gd = _load()
    assert gd.classify(0.5, 0.5, 0.5, 0.0, 0.0) != "NARROW"


def test_the_runs_whose_gate_is_held_are_exactly_those_selected_inside_the_warmup_hold() -> None:
    """The mechanism, asserted on the committed record as an identity rather than an overlap.

    If these two sets merely overlapped, HELD would be evidence of something else as well. They
    are identical, which is what makes "model selection reached inside the warmup window" the
    whole explanation and not a partial one.
    """
    if not _RECORD.is_file():
        pytest.skip("record not present")
    gd = _load()
    frame = pd.read_parquet(_RECORD)
    if "best_epoch" not in frame.columns:
        pytest.skip("record has no best_epoch")
    rows = gd.cells(frame)
    if not rows:
        pytest.skip("no gate diagnostics")

    held = {(c["dataset"], c["seed"]) for c in rows if c["verdict"] == "HELD"}
    inside = {
        (str(r["dataset"]), int(r["seed"]))
        for _, r in frame.iterrows()
        if int(r["best_epoch"]) < WARMUP_EPOCHS
    }
    assert held == inside, f"held={sorted(held)} inside={sorted(inside)}"

    # And when a gate is HELD it is HELD on every branch, not some of them.
    for dataset, seed in held:
        mine = [c for c in rows if (c["dataset"], c["seed"]) == (dataset, seed)]
        assert all(c["verdict"] == "HELD" for c in mine), (dataset, seed)


def test_over_half_the_cells_route_so_the_gate_is_not_broadly_degenerate() -> None:
    """The headline the guard's pass/fail obscured: the gate is not degenerate across endpoints.
    Guards the direction of the finding, not an exact count, since the record grows."""
    if not _RECORD.is_file():
        pytest.skip("record not present")
    gd = _load()
    rows = gd.cells(pd.read_parquet(_RECORD))
    if not rows:
        pytest.skip("no gate diagnostics")
    routing = sum(1 for c in rows if c["verdict"] == "ROUTING")
    near_constant = sum(
        1 for c in rows if c["verdict"] in {"PINNED OPEN", "PINNED SHUT"}
    )
    assert routing > len(rows) / 2, f"{routing} of {len(rows)} routing"
    assert near_constant < routing
