"""The failure that sank the previous version.

The 2024 implementation trained a network to predict MolWt, MolLogP, TPSA, NumHDonors and
NumHAcceptors -- five deterministic RDKit functions of the same SMILES string the network
received. It reported MAE 0.2134 and had learned a calculator.

This test exists so that cannot happen again without a red build. It is the most important test
in the repository.
"""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import Ridge
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler

from admet.featurisers.descriptors import (
    descriptor_names,
    featurise_descriptors,
    select_columns,
)

SRC = Path(__file__).resolve().parents[1] / "src" / "admet"
PROCESSED = Path(__file__).resolve().parents[2] / "data" / "processed"

FORBIDDEN_AS_LABELS = (
    "MolWt",
    "ExactMolWt",
    "MolLogP",
    "TPSA",
    "NumHDonors",
    "NumHAcceptors",
    "QED",
    "SAscore",
    "NumRotatableBonds",
)

#: Modules that decide what ``y`` is. None of them may reach the drug-likeness calculator, which
#: is how a computed quantity would get into a label column in the first place.
LABEL_PRODUCING_MODULES = (
    "data/clean.py",
    "data/prepare.py",
    "data/datamodule.py",
    "data/splits.py",
)

#: Above this, a label is suspected of being computed rather than measured. CLAUDE.md names R^2
#: above ~0.95 on a biological endpoint as a reason to stop and ask; a genuinely computed label
#: reaches ~1.0 from descriptors alone, while real ADMET endpoints sit far below.
SUSPICIOUS_R2 = 0.95

needs_processed = pytest.mark.skipif(
    not PROCESSED.is_dir() or not any(PROCESSED.glob("*.parquet")),
    reason="run `admet data prepare` first; the processed layer is gitignored",
)


@needs_processed
def test_no_rdkit_descriptor_is_used_as_a_target() -> None:
    """No label column in any processed dataset may be an RDKit descriptor name."""
    descriptors = {name.lower() for name in descriptor_names()}
    forbidden = {name.lower() for name in FORBIDDEN_AS_LABELS}

    for path in sorted(PROCESSED.glob("*.parquet")):
        columns = {c.lower() for c in pd.read_parquet(path).columns}
        # `y` is the only label column; everything else is an identifier or a feature input.
        assert "y" in columns, f"{path.stem}: no label column"
        offenders = (columns & descriptors) | (columns & forbidden)
        assert not offenders, (
            f"{path.stem}: column(s) named after an RDKit descriptor: {sorted(offenders)}. "
            f"Descriptors are input features and must never be a label (CLAUDE.md section 1)."
        )


def test_label_producing_code_does_not_import_druglikeness() -> None:
    """``admet.chem.druglikeness`` must not appear in the import graph of label-producing code.

    Structural enforcement: the rule holds even if someone forgets why it exists.
    """
    for relative in LABEL_PRODUCING_MODULES:
        path = SRC / relative
        if not path.is_file():
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imported: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)

        offenders = [
            name for name in imported if "druglikeness" in name or "sascor" in name.lower()
        ]
        assert not offenders, (
            f"{relative} imports {offenders}. Label-producing code must not reach the "
            f"drug-likeness calculator -- that is how a computed quantity becomes a label."
        )


def test_descriptors_are_not_written_into_the_label_column() -> None:
    """The processed label must not equal any descriptor of the same molecule.

    A direct check of the 2024 failure: if `y` IS MolWt, the two agree exactly, row for row.
    """
    sample = (
        pd.read_parquet(PROCESSED / "caco2_wang.parquet").head(40)
        if (PROCESSED / "caco2_wang.parquet").is_file()
        else None
    )
    if sample is None:
        pytest.skip("run `admet data prepare` first")

    computed = np.array([featurise_descriptors(s) for s in sample["smiles"]])
    labels = sample["y"].to_numpy()

    for index, name in enumerate(descriptor_names()):
        column = computed[:, index]
        if not np.isfinite(column).all():
            continue
        assert not np.allclose(column, labels, rtol=1e-6, atol=1e-6), (
            f"the label column is identical to the RDKit descriptor {name!r} -- "
            f"this is the 2024 failure exactly (CLAUDE.md section 1)"
        )


@needs_processed
@pytest.mark.slow
@pytest.mark.parametrize(
    "dataset",
    ["caco2_wang", "lipophilicity_astrazeneca", "ppbr_az", "vdss_lombardo", "solubility_aqsoldb"],
)
def test_labels_are_not_reproducible_from_input_alone(dataset: str) -> None:
    """A trivial RDKit-only model must NOT achieve near-perfect score on any endpoint.

    If it does, the labels are computed rather than measured, whatever their column is called.

    Ridge on the full descriptor set is deliberately a *strong* probe for this: a computed label
    is an exact function of these very numbers, so a linear model recovers it almost perfectly,
    while a measured biological endpoint keeps a large irreducible residual no matter how good
    the features are.
    """
    path = PROCESSED / f"{dataset}.parquet"
    if not path.is_file():
        pytest.skip(f"{dataset} not prepared")

    frame = pd.read_parquet(path)
    if len(frame) < 100:
        pytest.skip(f"{dataset} too small for this probe")

    features = np.array([featurise_descriptors(s) for s in frame["smiles"]])
    # The same column selection the pipeline applies, including the magnitude bound that removes
    # Ipc. Without it this probe diverges numerically and would pass for the wrong reason.
    keep = select_columns(features, drop_non_finite=True, drop_constant=True)
    features = np.nan_to_num(features[:, keep], nan=0.0)
    labels = frame["y"].to_numpy()

    x_train, x_test, y_train, y_test = train_test_split(
        features, labels, test_size=0.25, random_state=0
    )

    # Standardise before fitting. RDKit's Ipc descriptor is a product of adjacency-matrix
    # eigenvalues and routinely exceeds 1e30 on larger molecules; unscaled, it swamps Ridge's
    # regularisation and the fit diverges to an R^2 of around -1e12. That still passes the
    # assertion below, but for the wrong reason -- a probe that breaks numerically would not
    # reliably detect a genuinely computed label either, so it has to be sound to mean anything.
    # The scaler is fitted on the probe's own train split, not on all of it (CLAUDE.md section 6).
    scaler = StandardScaler().fit(x_train)
    model = Ridge(alpha=1.0).fit(scaler.transform(x_train), y_train)
    r2 = float(model.score(scaler.transform(x_test), y_test))

    assert r2 < SUSPICIOUS_R2, (
        f"{dataset}: a ridge regression on RDKit descriptors alone scores R^2={r2:.4f}, above the "
        f"{SUSPICIOUS_R2} threshold. On a biological endpoint that means the label is a computed "
        f"function of the molecule, not a measurement (CLAUDE.md section 1). Stop and check the "
        f"label's provenance before training anything."
    )
