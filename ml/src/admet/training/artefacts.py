"""Assert that a run actually produced what it claims to have produced.

**Why this exists.** On 2026-12-25 `results/figures/published_gap.png` was found never to have
rendered. `plots.plot_endpoint_comparison` read a column named `relative_gap`; `leaderboard.py`
writes `gap_vs_same_class`. The call site caught the resulting error, printed one `skipped:` line
and carried on with a zero exit status -- so the command reported success, the line scrolled past
in a long run, and the figure was absent for weeks without anything failing.
The next day `python -m admet.cli` was found to exit 0 without running anything, for want of a
`__main__` guard -- the same shape of failure: the code path appeared to run and did not.

Checking the exit status proves a process ended. It does not prove a file was written. These
helpers check the file.

A file of zero bytes counts as missing: matplotlib and pandas both create the file before writing
it, so an interrupted write leaves a plausible-looking path with nothing in it.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from pathlib import Path

logger = logging.getLogger(__name__)


class MissingArtefactError(RuntimeError):
    """A run finished without writing an output it was supposed to write."""


def check_artefacts(expected: Mapping[str, Path], *, context: str) -> None:
    """Raise unless every named artefact exists and is non-empty.

    Args:
        expected: what the run promised, as description -> path. The description is what the
            error message says, so write it as a reader would need it ("the loss curve", not
            "fig1").
        context: what produced these, for the message -- a dataset, a run id, a command.

    Raises:
        MissingArtefactError: naming every missing artefact at once. All of them, deliberately:
            fixing one at a time, with a full run between each, is how this goes unnoticed.
    """
    problems: list[str] = []
    for description, path in expected.items():
        if not path.exists():
            problems.append(f"{description}: {path} was never written")
        elif path.is_file() and path.stat().st_size == 0:
            problems.append(f"{description}: {path} exists but is empty")

    if problems:
        listed = "\n  - ".join(problems)
        raise MissingArtefactError(
            f"{context} reported success but did not produce everything it claims:\n"
            f"  - {listed}\n"
            "The run's exit status is not evidence that a file was written."
        )
    logger.debug("%s: all %d expected artefacts present", context, len(expected))


def warn_on_missing(expected: Mapping[str, Path], *, context: str) -> list[str]:
    """`check_artefacts`, but logs a warning instead of raising, and returns the problems.

    For the places where a missing artefact genuinely should not stop a long sweep -- but must
    still be *visible*, at warning level, not swallowed at debug.
    """
    try:
        check_artefacts(expected, context=context)
    except MissingArtefactError as error:
        logger.warning("%s", error)
        return [line.strip("- ") for line in str(error).splitlines() if line.startswith("  - ")]
    return []


def existing(paths: Iterable[Path]) -> list[Path]:
    """The subset that exists and is non-empty, for reporting what a sweep did manage."""
    return [p for p in paths if p.exists() and (not p.is_file() or p.stat().st_size > 0)]
