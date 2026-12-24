"""The task vocabulary, in one place.

The generated endpoint configs say ``binary`` or ``regression`` -- those strings come from
``scripts/generate_data_configs.py``, which derives them from PyTDC's own metric metadata. Code
elsewhere naturally reaches for ``classification``, and the two were briefly out of step: duplicate
resolution tested ``task == "classification"`` and so fell through to the regression branch for all
13 binary endpoints, where the median of a disagreeing pair is 0.5 -- an impossible label.

The important part is not the alias list but :func:`is_classification` refusing an unknown string.
A boolean test with an ``else`` branch silently treats every typo as the other task; a function
that raises makes the mistake loud the first time it is made.
"""

from __future__ import annotations

from typing import Final

#: Everything the project may call a two-class task. ``binary`` is what the configs use.
CLASSIFICATION_TASKS: Final[frozenset[str]] = frozenset({"binary", "classification"})

#: Everything the project may call a continuous task.
REGRESSION_TASKS: Final[frozenset[str]] = frozenset({"regression"})


def is_classification(task: str) -> bool:
    """True for a two-class task, False for regression. Raises on anything else.

    Deliberately not ``task in CLASSIFICATION_TASKS``: that would quietly answer False for a
    misspelling and send a binary endpoint down the regression path.
    """
    if task in CLASSIFICATION_TASKS:
        return True
    if task in REGRESSION_TASKS:
        return False
    raise ValueError(
        f"unknown task {task!r}; expected one of "
        f"{sorted(CLASSIFICATION_TASKS | REGRESSION_TASKS)}. The endpoint configs are generated "
        f"by scripts/generate_data_configs.py -- change the generator, not this list, if TDC's "
        f"vocabulary has moved."
    )
