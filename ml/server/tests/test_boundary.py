"""The import boundary, as a test rather than a promise.

``ml/server/`` must not pull in training machinery. This fails if someone adds a convenient
import of Lightning's trainer, Optuna or ``admet.data`` -- convenient being exactly how a lean
inference container stops being lean.
"""

from __future__ import annotations

FORBIDDEN = ("lightning.pytorch.trainer", "optuna", "mlflow", "admet.data")


def test_server_imports_no_training_code() -> None:
    """Importing the app must not import anything on the forbidden list."""
    raise NotImplementedError
