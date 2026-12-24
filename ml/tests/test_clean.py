"""Cleaning: what survives, what is dropped, and whether the arithmetic closes.

The phase 1 gate requires the drop count per dataset to be explainable, which in practice means
two things these tests enforce: every removed row carries a reason, and
``raw == cleaned + dropped + merged`` for every endpoint.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import yaml

from admet.data.clean import (
    assert_no_leakage,
    clean_dataset,
    resolve_cross_split_duplicates,
    summarise_drops,
    write_drop_log,
)

CONFIG_DIR = Path(__file__).resolve().parents[1] / "configs"


@pytest.fixture(scope="module")
def clean_cfg() -> dict[str, object]:
    loaded: dict[str, object] = yaml.safe_load((CONFIG_DIR / "clean" / "default.yaml").read_text())
    return loaded


def _frame(rows: list[tuple[str, str, float, str]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["Drug_ID", "Drug", "Y", "split"])


def test_nitrogen_survives_the_element_filter(clean_cfg: dict[str, object]) -> None:
    """Under YAML 1.1 a bare `N` is boolean false. If that happened, most drugs would vanish.

    This is the specific failure the config's quoting comment warns about, checked rather than
    trusted: pyridine contains nothing but carbon and nitrogen.
    """
    allowed = clean_cfg["allowed_elements"]
    assert all(isinstance(symbol, str) for symbol in allowed), (
        f"allowed_elements contains a non-string: {allowed}"
    )
    assert "N" in allowed

    cleaned, drops = clean_dataset(
        _frame([("pyridine", "c1ccncc1", 1.0, "train_val")]), config=clean_cfg, dataset="t"
    )
    assert len(cleaned) == 1, f"nitrogen-containing molecule was dropped: {drops}"


def test_salt_is_stripped_to_its_parent(clean_cfg: dict[str, object]) -> None:
    """A measured property belongs to the parent compound, not to its sodium."""
    cleaned, _ = clean_dataset(
        _frame([("sodium benzoate", "[Na+].[O-]C(=O)c1ccccc1", 1.0, "train_val")]),
        config=clean_cfg,
        dataset="t",
    )
    assert len(cleaned) == 1
    assert "Na" not in cleaned.iloc[0]["smiles"]
    assert "c1ccccc1" in cleaned.iloc[0]["smiles"]


def test_salt_stripping_precedes_the_element_filter(clean_cfg: dict[str, object]) -> None:
    """Order matters: sodium is not an allowed element, but sodium salts must still survive.

    Filtering first would drop every sodium salt -- a large share of real drugs -- and silently
    narrow the applicability domain the model is later judged on.
    """
    assert "Na" not in clean_cfg["allowed_elements"]
    cleaned, drops = clean_dataset(
        _frame([("sodium benzoate", "[Na+].[O-]C(=O)c1ccccc1", 1.0, "train_val")]),
        config=clean_cfg,
        dataset="t",
    )
    assert len(cleaned) == 1, f"a sodium salt was dropped: {[d.reason for d in drops]}"


def test_unparseable_molecule_is_dropped_with_a_reason(clean_cfg: dict[str, object]) -> None:
    cleaned, drops = clean_dataset(
        _frame([("broken", "C(C(C", 1.0, "train_val")]), config=clean_cfg, dataset="t"
    )
    assert len(cleaned) == 0
    assert len(drops) == 1
    assert drops[0].reason
    assert drops[0].dataset == "t"


def test_inorganic_compound_is_dropped(clean_cfg: dict[str, object]) -> None:
    """AqSolDB carries inorganic salts; no featuriser here has a representation for them."""
    cleaned, drops = clean_dataset(
        _frame([("salt", "[Na+].[Cl-]", 1.0, "train_val")]), config=clean_cfg, dataset="t"
    )
    assert len(cleaned) == 0
    assert drops[0].reason == "no_organic_fragment"


def test_duplicates_collapse_by_inchikey(clean_cfg: dict[str, object]) -> None:
    """Two spellings of one molecule become one row, with the replicate count recorded."""
    cleaned, _ = clean_dataset(
        _frame(
            [
                ("a", "OCC", 1.0, "train_val"),
                ("b", "CCO", 3.0, "train_val"),  # same molecule, different SMILES
            ]
        ),
        config=clean_cfg,
        dataset="t",
    )
    assert len(cleaned) == 1
    assert cleaned.iloc[0]["n_replicates"] == 2
    assert cleaned.iloc[0]["y"] == pytest.approx(2.0)  # median of 1.0 and 3.0


def test_every_dropped_row_is_logged_individually(clean_cfg: dict[str, object]) -> None:
    """A conflicting group discards every row in it, so every row must appear in the log.

    Logging once per GROUP left the rest unaccounted for and broke the gate's row arithmetic --
    this test is the regression guard for that bug.
    """
    config = dict(clean_cfg)
    config["aggregate"] = "drop"
    rows = _frame([("a", "OCC", 1.0, "train_val"), ("b", "CCO", 3.0, "train_val")])
    cleaned, drops = clean_dataset(rows, config=config, dataset="t")

    assert len(cleaned) == 0
    assert len(drops) == 2, "a dropped duplicate group must log one row per raw row"
    assert len(rows) == len(cleaned) + len(drops)


def test_row_arithmetic_closes(clean_cfg: dict[str, object]) -> None:
    """raw == cleaned + dropped + merged, the gate's explainability condition."""
    rows = _frame(
        [
            ("a", "OCC", 1.0, "train_val"),
            ("b", "CCO", 1.2, "train_val"),  # merges with a
            ("c", "[Na+].[Cl-]", 2.0, "train_val"),  # dropped, inorganic
            ("d", "c1ccccc1", 3.0, "test"),
        ]
    )
    cleaned, drops = clean_dataset(rows, config=clean_cfg, dataset="t")
    merged = int(cleaned["n_replicates"].sum() - len(cleaned))
    assert len(rows) == len(cleaned) + len(drops) + merged


def test_acyclic_molecules_get_their_own_scaffold(clean_cfg: dict[str, object]) -> None:
    """Grouping every acyclic compound under "" would put them all in one split."""
    cleaned, _ = clean_dataset(
        _frame(
            [
                ("hexane", "CCCCCC", 1.0, "train_val"),
                ("octane", "CCCCCCCC", 2.0, "train_val"),
            ]
        ),
        config=clean_cfg,
        dataset="t",
    )
    scaffolds = cleaned["scaffold"].tolist()
    assert len(set(scaffolds)) == 2
    assert all(s.startswith("acyclic:") for s in scaffolds)


def test_ring_molecules_share_a_murcko_scaffold(clean_cfg: dict[str, object]) -> None:
    """Two substituted benzenes must share one scaffold, or the split is not scaffold-based."""
    cleaned, _ = clean_dataset(
        _frame(
            [
                ("toluene", "Cc1ccccc1", 1.0, "train_val"),
                ("ethylbenzene", "CCc1ccccc1", 2.0, "train_val"),
            ]
        ),
        config=clean_cfg,
        dataset="t",
    )
    assert len(set(cleaned["scaffold"])) == 1


def test_leakage_assertion_fires() -> None:
    frame = pd.DataFrame(
        {
            "inchikey": ["SAME", "SAME"],
            "split": ["train_val", "test"],
        }
    )
    with pytest.raises(ValueError, match="both train_val and test"):
        assert_no_leakage(frame, dataset="t")


def test_cross_split_policy_keeps_the_test_row() -> None:
    """The test set is what comparability rests on, so the train-side copy is the one removed."""
    frame = pd.DataFrame(
        {
            "inchikey": ["SAME", "SAME", "OTHER"],
            "split": ["train_val", "test", "train_val"],
            "smiles": ["CCO", "CCO", "CCN"],
        }
    )
    kept, drops = resolve_cross_split_duplicates(frame, dataset="t", policy="drop_from_train")

    assert len(drops) == 1
    assert list(kept["split"]) == ["test", "train_val"]
    assert set(kept.loc[kept["split"] == "test", "inchikey"]) == {"SAME"}
    assert_no_leakage(kept, dataset="t")


def test_cross_split_policy_fail_raises() -> None:
    frame = pd.DataFrame(
        {"inchikey": ["SAME", "SAME"], "split": ["train_val", "test"], "smiles": ["CCO", "CCO"]}
    )
    with pytest.raises(ValueError, match="after standardisation"):
        resolve_cross_split_duplicates(frame, dataset="t", policy="fail")


def test_unknown_cross_split_policy_is_refused() -> None:
    frame = pd.DataFrame(
        {"inchikey": ["SAME", "SAME"], "split": ["train_val", "test"], "smiles": ["CCO", "CCO"]}
    )
    with pytest.raises(ValueError, match=r"unknown clean\.cross_split_duplicates"):
        resolve_cross_split_duplicates(frame, dataset="t", policy="whatever")


def test_missing_split_column_is_refused(clean_cfg: dict[str, object]) -> None:
    frame = pd.DataFrame({"Drug_ID": ["a"], "Drug": ["CCO"], "Y": [1.0]})
    with pytest.raises(ValueError, match="`split` column"):
        clean_dataset(frame, config=clean_cfg, dataset="t")


def test_drop_log_round_trips(tmp_path: Path, clean_cfg: dict[str, object]) -> None:
    _, drops = clean_dataset(
        _frame([("broken", "C(C(C", 1.0, "train_val")]), config=clean_cfg, dataset="t"
    )
    path = tmp_path / "drops.csv"
    digest = write_drop_log(drops, path)

    assert path.is_file()
    assert len(digest) == 64
    written = pd.read_csv(path)
    assert list(written.columns) == ["dataset", "smiles", "reason"]
    assert len(written) == 1


def test_summarise_drops_groups_by_reason() -> None:
    from admet.data.clean import Drop

    summary = summarise_drops(
        [Drop("d", "X", "unparseable_smiles"), Drop("d", "Y", "unparseable_smiles")]
    )
    assert summary.iloc[0]["count"] == 2
    assert summary.iloc[0]["reason"] == "unparseable_smiles"


def test_binary_endpoints_collapse_by_majority_not_median(clean_cfg: dict[str, object]) -> None:
    """The configs say `binary`, not `classification`.

    Regression guard. Duplicate resolution originally tested ``task == "classification"`` and so
    fell through to the regression branch for all 13 binary endpoints, where the median of a
    disagreeing pair is 0.5 -- a label no binary endpoint can have. No invalid label actually
    reached disk, which is exactly why this needs a test rather than a memory.
    """
    rows = _frame(
        [
            ("a", "OCC", 1.0, "train_val"),
            ("b", "CCO", 0.0, "train_val"),
            ("c", "OC(C)C", 1.0, "train_val"),
        ]
    )
    cleaned, _ = clean_dataset(rows, config=clean_cfg, dataset="t", task="binary")
    surviving = set(cleaned["y"].tolist())
    assert 0.5 not in surviving, "a binary duplicate pair was averaged into an impossible label"
    assert surviving <= {0.0, 1.0}


def test_every_generated_config_declares_a_known_task() -> None:
    """A typo in the generator would otherwise send an endpoint down the wrong branch silently."""
    from admet.tasks import is_classification

    config_dir = Path(__file__).resolve().parents[1] / "configs" / "data"
    for path in sorted(config_dir.glob("*.yaml")):
        task = yaml.safe_load(path.read_text())["task"]
        is_classification(task)  # raises on anything unrecognised


def test_unknown_task_is_refused_rather_than_treated_as_regression() -> None:
    from admet.tasks import is_classification

    with pytest.raises(ValueError, match="unknown task"):
        is_classification("classifcation")  # codespell:ignore
