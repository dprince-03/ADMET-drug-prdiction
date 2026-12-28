"""The capture layer. A result that cannot be traced to a commit and a dataset state is not a
result, so the record refusing to be written without one is behaviour worth a test."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from admet.training.record import (
    REQUIRED_MINIMOL_FIELDS,
    append_parquet,
    data_hash,
    write_run_record,
)


def _record(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "run_id": "caco2_wang-gnn-scratch-seed0-abc123",
        "dataset": "caco2_wang",
        "git_sha": "deadbeef",
        "data_hash": "0123456789abcdef",
        "test_metric": 0.31,
    }
    base.update(overrides)
    return base


def test_run_record_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "runs.parquet"
    write_run_record(_record(), path)
    frame = pd.read_parquet(path)
    assert len(frame) == 1
    assert frame.run_id.iloc[0] == "caco2_wang-gnn-scratch-seed0-abc123"


@pytest.mark.parametrize("field", ["git_sha", "data_hash", "run_id"])
def test_run_record_refuses_an_untraceable_result(tmp_path: Path, field: str) -> None:
    with pytest.raises(ValueError, match=field):
        write_run_record(_record(**{field: ""}), tmp_path / "runs.parquet")


@pytest.mark.parametrize("field", REQUIRED_MINIMOL_FIELDS)
def test_minimol_run_refuses_untraceable_embeddings(tmp_path: Path, field: str) -> None:
    """Cached vectors sit between the model and the score, so they need the same discipline.

    Re-extracting with another minimol version or changed extraction code silently changes every
    number. A row that cannot name its extraction cannot be compared with any other row.
    """
    full = {
        "branches": "minimol",
        "minimol_version": "1.3.5",
        "minimol_extraction_sha": "abc123",
        "minimol_embedding_sha256": "deadbeef",
    }
    write_run_record(_record(**full), tmp_path / "ok.parquet")  # complete: accepted
    with pytest.raises(ValueError, match=field):
        write_run_record(_record(**{**full, field: ""}), tmp_path / "runs.parquet")


def test_non_minimol_runs_need_no_embedding_provenance(tmp_path: Path) -> None:
    """Twenty-one other configs never read the vectors; demanding their hash would be noise."""
    write_run_record(_record(branches="gnn,lstm"), tmp_path / "runs.parquet")
    assert (tmp_path / "runs.parquet").is_file()


def test_run_record_appends_rather_than_overwrites(tmp_path: Path) -> None:
    """A sweep that dies halfway must keep the runs it already finished."""
    path = tmp_path / "runs.parquet"
    write_run_record(_record(run_id="one"), path)
    write_run_record(_record(run_id="two"), path)
    assert sorted(pd.read_parquet(path).run_id) == ["one", "two"]


def test_data_hash_changes_when_the_data_changes(tmp_path: Path) -> None:
    target = tmp_path / "fold.parquet"
    target.write_bytes(b"a" * 100)
    before = data_hash(tmp_path)
    target.write_bytes(b"a" * 200)
    assert data_hash(tmp_path) != before


def test_data_hash_is_stable_for_unchanged_data(tmp_path: Path) -> None:
    (tmp_path / "fold.parquet").write_bytes(b"a" * 100)
    assert data_hash(tmp_path) == data_hash(tmp_path)


def test_append_parquet_creates_then_appends(tmp_path: Path) -> None:
    path = tmp_path / "history.parquet"
    append_parquet(pd.DataFrame([{"epoch": 0}]), path)
    append_parquet(pd.DataFrame([{"epoch": 1}]), path)
    assert list(pd.read_parquet(path).epoch) == [0, 1]


def test_minimol_runs_are_not_recorded_as_scratch() -> None:
    """`scratch` means the encoder started random. MiniMol's never does.

    ADR-0014 kept the from-scratch and stage-1 rows so the gap to MiniMol measures the return on
    pretraining scale. Filing MiniMol under `scratch` would put it on the wrong side of that axis
    and quietly answer the question the configurations exist to ask.
    """
    source = Path("src/admet/training/loop.py").read_text(encoding="utf-8")
    assert 'regime = "minimol" if "minimol" in module.branches else "scratch"' in source
