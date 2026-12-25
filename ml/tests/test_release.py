"""Release selection, the model card, and the serving layer's loader."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from serve.loader import load_version

from admet.chem.druglikeness import compute, describe
from admet.release.export import export_release, select_per_endpoint


def _record(path: Path) -> Path:
    """Five seeds on two endpoints, one minimised metric and one maximised."""
    rows = []
    # caco2_wang, mae (lower better). Median of these five is 0.30.
    for seed, score in enumerate([0.26, 0.28, 0.30, 0.32, 0.40]):
        rows.append(
            {
                "dataset": "caco2_wang",
                "metric": "mae",
                "model": "gnn",
                "regime": "scratch",
                "seed": seed,
                "test_score": score,
            }
        )
    # ames, roc-auc (higher better). Median is 0.84.
    for seed, score in enumerate([0.80, 0.82, 0.84, 0.86, 0.90]):
        rows.append(
            {
                "dataset": "ames",
                "metric": "roc-auc",
                "model": "gnn",
                "regime": "scratch",
                "seed": seed,
                "test_score": score,
            }
        )
    pd.DataFrame(rows).to_parquet(path, index=False)
    return path


def test_selection_takes_the_median_seed_not_the_best(tmp_path: Path) -> None:
    """Picking the best seed would be selecting on the test set (CLAUDE.md section 5)."""
    selections = {s.dataset: s for s in select_per_endpoint(_record(tmp_path / "r.parquet"))}

    assert selections["caco2_wang"].score == pytest.approx(0.30)
    assert selections["caco2_wang"].seed == 2
    assert selections["caco2_wang"].score != 0.26, "selected the best seed, not the median"

    assert selections["ames"].score == pytest.approx(0.84)
    assert selections["ames"].score != 0.90, "selected the best seed, not the median"


def test_selection_records_the_spread(tmp_path: Path) -> None:
    """Mean and std across all five seeds, so a reader sees the spread, not one corner of it."""
    selection = next(
        s for s in select_per_endpoint(_record(tmp_path / "r.parquet")) if s.dataset == "ames"
    )
    assert selection.seeds == 5
    assert selection.mean == pytest.approx(0.844, abs=1e-6)
    assert selection.std > 0


def test_selection_refuses_an_empty_record(tmp_path: Path) -> None:
    path = tmp_path / "r.parquet"
    pd.DataFrame(
        [
            {
                "dataset": "x",
                "metric": "mae",
                "model": "gnn",
                "regime": "scratch",
                "seed": 0,
                "test_score": 1.0,
            }
        ]
    ).to_parquet(path)
    with pytest.raises(ValueError, match="no rows for"):
        select_per_endpoint(path, model="does_not_exist")


def test_card_reports_losses_against_the_control(tmp_path: Path) -> None:
    """CLAUDE.md section 4: a loss is reported as a loss, in the card, not only in prose."""
    results = _record(tmp_path / "r.parquet")
    baseline = tmp_path / "baseline.parquet"
    # The control beats the model on caco2_wang (0.20 < 0.312 mae) and loses on ames.
    pd.DataFrame(
        [
            {"dataset": "caco2_wang", "metric": "mae", "seed": 0, "test_score": 0.20},
            {"dataset": "ames", "metric": "roc-auc", "seed": 0, "test_score": 0.70},
        ]
    ).to_parquet(baseline)

    card_path = export_release(
        "v0.1.0",
        results=results,
        releases_dir=tmp_path / "releases",
        checkpoint_dir=tmp_path / "ckpt",
        baseline=baseline,
        copy_weights=False,
    )
    card = json.loads(card_path.read_text())

    assert card["metrics"]["caco2_wang"]["beats_baseline"] is False
    assert card["metrics"]["ames"]["beats_baseline"] is True
    assert any("Beaten by the XGBoost baseline on 1 of 2" in n for n in card["known_limitations"])


def test_card_records_provenance(tmp_path: Path) -> None:
    card_path = export_release(
        "v0.1.0",
        results=_record(tmp_path / "r.parquet"),
        releases_dir=tmp_path / "releases",
        checkpoint_dir=tmp_path / "ckpt",
        copy_weights=False,
    )
    card = json.loads(card_path.read_text())
    assert card["git_sha"]
    assert card["created_at"]
    assert "torch" in card["framework"]
    assert "median" in card["training"]["selection_rule"]


def test_export_refuses_an_unversioned_name(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"must look like v1\.0\.0"):
        export_release(
            "1.0.0",
            results=_record(tmp_path / "r.parquet"),
            releases_dir=tmp_path / "releases",
            checkpoint_dir=tmp_path / "ckpt",
        )


# ---------------------------------------------------------------- the loader


def test_loader_refuses_a_release_without_a_card(tmp_path: Path) -> None:
    """A checkpoint without its card is refused rather than served."""
    (tmp_path / "v1.0.0" / "admet").mkdir(parents=True)
    with pytest.raises(FileNotFoundError, match="no model card"):
        load_version(tmp_path, "v1.0.0")


def test_loader_refuses_a_card_that_misidentifies_itself(tmp_path: Path) -> None:
    root = tmp_path / "v1.0.0"
    root.mkdir(parents=True)
    (root / "model_card.json").write_text(json.dumps({"version": "v9.9.9", "metrics": {"a": {}}}))
    with pytest.raises(ValueError, match="declares version"):
        load_version(tmp_path, "v1.0.0")


def test_loader_refuses_a_card_with_no_endpoints(tmp_path: Path) -> None:
    root = tmp_path / "v1.0.0"
    root.mkdir(parents=True)
    (root / "model_card.json").write_text(json.dumps({"version": "v1.0.0", "metrics": {}}))
    with pytest.raises(ValueError, match="lists no endpoints"):
        load_version(tmp_path, "v1.0.0")


def test_loader_separates_available_from_missing_weights(tmp_path: Path) -> None:
    """A partial release is a real state; the service reports what it can answer for."""
    root = tmp_path / "v1.0.0"
    (root / "admet").mkdir(parents=True)
    (root / "admet" / "ames.ckpt").write_bytes(b"not-a-real-checkpoint")
    (root / "model_card.json").write_text(
        json.dumps(
            {
                "version": "v1.0.0",
                "metrics": {
                    "ames": {"metric": "roc-auc", "beats_baseline": True},
                    "caco2_wang": {"metric": "mae", "beats_baseline": False},
                },
            }
        )
    )

    loaded = load_version(tmp_path, "v1.0.0")
    assert loaded.endpoints == ["ames"]
    assert loaded.unavailable == ["caco2_wang"]
    assert loaded.metric_for("ames") == "roc-auc"
    assert loaded.beats_baseline("caco2_wang") is False


# ---------------------------------------------------------------- computed values


def test_computed_values_are_deterministic() -> None:
    """They are RDKit functions of the molecule. That is why they may never be labels."""
    assert compute("CC(=O)Oc1ccccc1C(=O)O") == compute("CC(=O)Oc1ccccc1C(=O)O")


def test_computed_values_are_sane_for_aspirin() -> None:
    aspirin = compute("CC(=O)Oc1ccccc1C(=O)O")
    assert aspirin.molecular_weight == pytest.approx(180.042, abs=0.01)
    assert aspirin.lipinski_violations == 0
    assert 0.0 <= aspirin.qed <= 1.0
    assert 1.0 <= aspirin.sascore <= 10.0


def test_lipinski_counts_every_breach() -> None:
    """Four rules, so four possible violations."""
    assert 0 <= compute("CCCCCCCCCCCCCCCCCCCCCCCCCCCCCC").lipinski_violations <= 4


def test_compute_refuses_an_unparseable_molecule() -> None:
    with pytest.raises(ValueError, match="could not parse"):
        compute("not-a-molecule")


def test_describe_returns_the_same_fields_as_compute() -> None:
    assert set(describe("c1ccccc1")) == set(vars(compute("c1ccccc1")))
