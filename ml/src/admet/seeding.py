"""One seeding call, used by every entrypoint before anything random happens.

Kept in its own module so there is exactly one of it. Seeding scattered across entrypoints is
how two runs of "the same" config stop matching, which would silently void R-1.
"""

from __future__ import annotations


def seed_everything(seed: int, deterministic: bool = True) -> int:
    """Seed Python, NumPy, torch and the dataloader workers.

    Controls the scaffold split of ``train_val``, weight initialisation, dropout and dataloader
    shuffling (09-EXPERIMENT-PROTOCOL section 3). The TDC train/test split is NOT affected --
    that is supplied by the benchmark group and used verbatim.

    Returns the seed, so callers can record what was actually set.
    """
    raise NotImplementedError
