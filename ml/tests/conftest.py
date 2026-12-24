"""Shared fixtures. Aspirin is the gate molecule and appears in several tests."""

from __future__ import annotations

import pytest

ASPIRIN = "CC(=O)OC1=CC=CC=C1C(=O)O"
ASPIRIN_HEAVY_ATOMS = 13
ASPIRIN_BONDS = 13
ASPIRIN_DIRECTED_EDGES = 26  # PyG stores each bond as two directed entries


@pytest.fixture
def aspirin() -> str:
    return ASPIRIN
