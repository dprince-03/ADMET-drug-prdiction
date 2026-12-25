"""One seeding call, used by every entrypoint before anything random happens.

Kept in its own module so there is exactly one of it. Seeding scattered across entrypoints is
how two runs of "the same" config stop matching, which would silently void R-1.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


def seed_everything(seed: int, deterministic: bool = True) -> int:
    """Seed Python, NumPy, torch and the dataloader workers.

    Controls weight initialisation, dropout, dataloader shuffling and Optuna's sampler
    (09-EXPERIMENT-PROTOCOL section 3).

    Neither the train/test split nor the train/validation split is affected: both are supplied by
    the benchmark group and used verbatim ([ADR-0013](../../../docs/adr/0013-tdc-supplied-validation-split.md)).
    The seed is passed *to* TDC's `get_train_valid_split`, which uses it to choose a different
    partition per seed, but the partitioning itself is theirs, not ours.

    With ``deterministic``, cuDNN's autotuner is disabled and torch is asked for deterministic
    kernels. ``warn_only=True`` is deliberate: several PyTorch Geometric scatter operations have no
    deterministic implementation, and raising would make the GNN untrainable. A warning that
    reproducibility is approximate on those ops is more useful than a crash, and R-1's check is
    run-to-run equality of the reported metric, which survives it.

    Returns the seed, so callers can record what was actually set.
    """
    if seed < 0:
        raise ValueError(f"seed must be non-negative, got {seed}")

    # Set before torch is touched: CUBLAS reads this at initialisation, and setting it afterwards
    # has no effect on an already-initialised handle.
    if deterministic:
        os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")

    import lightning as pl
    import torch

    pl.seed_everything(seed, workers=True)

    if deterministic:
        torch.use_deterministic_algorithms(True, warn_only=True)
        torch.backends.cudnn.benchmark = False
        torch.backends.cudnn.deterministic = True

    logger.info("seeded everything with %d (deterministic=%s)", seed, deterministic)
    return seed
