"""The import boundary, as a test rather than a promise.

``ml/serve/`` must not pull in training machinery. This fails if someone adds a convenient
import of Lightning's trainer, Optuna or ``admet.data`` -- convenient being exactly how a lean
inference container stops being lean.
"""

from __future__ import annotations

import subprocess
import sys

FORBIDDEN = ("lightning.pytorch.trainer", "optuna", "mlflow", "admet.data")


def test_server_imports_no_training_code() -> None:
    """Importing the app must not import anything on the forbidden list.

    Run in a SUBPROCESS, deliberately. Checking `sys.modules` in this process would pass or fail
    depending on what the rest of the test session had already imported -- and the whole suite
    imports Lightning -- so an in-process check would be meaningless here and would silently stop
    protecting anything.
    """
    source = (
        "import sys; import serve.app; "
        f"bad=[m for m in {FORBIDDEN!r} if m in sys.modules]; "
        "print(','.join(bad))"
    )
    finished = subprocess.run(
        [sys.executable, "-c", source],
        capture_output=True,
        text=True,
        check=False,
    )
    assert finished.returncode == 0, f"importing serve.app failed:\n{finished.stderr}"

    leaked = [name for name in finished.stdout.strip().split(",") if name]
    assert not leaked, (
        f"serve.app pulled in training machinery: {leaked}. The inference container installs the "
        f"`serve` extra only, so this import would fail at container startup, not here."
    )


def test_forbidden_list_matches_the_documented_boundary() -> None:
    """ADR-0009 names what the service may import; this list is its complement."""
    assert "admet.data" in FORBIDDEN
    assert "optuna" in FORBIDDEN
    assert "mlflow" in FORBIDDEN


# ------------------------------------------------------------------ the domain verdict


def test_applicability_import_does_not_breach_the_boundary() -> None:
    """`serve.app` imports `admet.eval.applicability`; that must stay training-free."""
    source = (
        "import sys; import admet.eval.applicability; "
        f"print(','.join(m for m in {FORBIDDEN!r} if m in sys.modules))"
    )
    finished = subprocess.run(
        [sys.executable, "-c", source], capture_output=True, text=True, check=False
    )
    assert finished.returncode == 0, finished.stderr
    assert finished.stdout.strip() == ""


def _run(snippet: str) -> str:
    """Run a snippet in a subprocess, which is where `serve` is importable.

    pytest's rootdir handling does not put `ml/` on sys.path, so an in-process `import serve`
    fails here. The subprocess inherits the working directory instead, which Python adds itself.
    """
    finished = subprocess.run(
        [sys.executable, "-c", snippet], capture_output=True, text=True, check=False
    )
    assert finished.returncode == 0, finished.stderr
    return finished.stdout.strip()


def test_a_missing_thresholds_file_does_not_stop_the_service() -> None:
    """Without thresholds the service still serves computed values and reports no band.

    Refusing to start would take the computed values down too, for a feature that is advisory.
    Inventing a global threshold instead would be worse than saying nothing -- the whole point of
    ADR-0010 is that one global number is wrong for every endpoint.
    """
    output = _run(
        "import os; os.environ['ADMET_APPLICABILITY']='/nonexistent/x.json';"
        "from serve.app import load_applicability;"
        "t, r = load_applicability(); print(len(t), len(r))"
    )
    assert output == "0 0"


def test_no_thresholds_means_no_verdict_not_a_guess() -> None:
    output = _run(
        "import os; os.environ['ADMET_APPLICABILITY']='/nonexistent/x.json';"
        "from serve import app;"
        "app._DOMAIN = {}; print(app.assess_domain('CCO'))"
    )
    assert output == "{}"


def test_a_molecule_is_banded_against_every_calibrated_endpoint() -> None:
    """When thresholds and reference sets are present, every endpoint gets a verdict.

    Skipped rather than failed when the artefacts are absent: they are regenerable and
    gitignored, so their absence is a clean checkout, not a defect.
    """
    output = _run(
        "import json, pathlib;"
        "p = pathlib.Path('artifacts/applicability.json');"
        "print('SKIP') if not p.is_file() else None;"
        "import sys;"
        "sys.exit(0) if not p.is_file() else None;"
        "from serve.app import startup, assess_domain;"
        "startup();"
        "v = assess_domain('CC(=O)Oc1ccccc1C(=O)O');"
        "print(len(v), all('band' in x and 'similarity' in x for x in v.values()))"
    )
    if output.startswith("SKIP"):
        import pytest

        pytest.skip("applicability artefacts not generated in this checkout")
    count, complete = output.split()
    assert int(count) > 0
    assert complete == "True"
