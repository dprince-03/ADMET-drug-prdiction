"""The capture layer. A result that cannot be traced to a commit and a dataset state is not a
result, so the record refusing to be written without one is behaviour worth a test."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from admet.training.record import append_parquet, data_hash, write_run_record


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
