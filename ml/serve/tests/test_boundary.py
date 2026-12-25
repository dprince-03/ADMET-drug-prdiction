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
