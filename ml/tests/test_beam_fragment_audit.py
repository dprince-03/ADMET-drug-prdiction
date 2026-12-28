"""The residual single-fragment predictions are a ranking problem, not a truncation one.

After the beam-termination fix, 65% of top-1 beams contain a `.` against 71-77% of targets, so
roughly 12 points of targets still receive a single-fragment top-1 against a multi-fragment
reference. The old bug produced exactly that symptom, so a large correction is not by itself
evidence of a complete one.

`scripts/beam_fragment_audit.py` separates the two causes with one observable: for those residual
cases, does a multi-fragment candidate appear ANYWHERE in the beam? Present means the search
reaches them and ranks them below a single-fragment answer (ranking). Absent means the search
still is not reaching them (truncation, and top-k would remain a decoder artefact).

Measured 2026-12-28 over 800 canonical test products: 104 of 108 residual cases (96.3%) carry a
multi-fragment candidate elsewhere in the beam, and every beam returned the full width of 10.

These tests drive the classifier over hand-built beams, so the decision rule is exercised without
a GPU. Per §7c the must-PASS case is first: stuck on "STILL TRUNCATED" is the conservative-looking
answer, and it would look identical to a correct classifier from outside.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "beam_fragment_audit",
    Path(__file__).resolve().parent.parent / "scripts" / "beam_fragment_audit.py",
)
assert _SPEC and _SPEC.loader
beam_fragment_audit = importlib.util.module_from_spec(_SPEC)
sys.modules["beam_fragment_audit"] = beam_fragment_audit
_SPEC.loader.exec_module(beam_fragment_audit)


def _report(rate: float) -> dict[str, object]:
    return {"residual_with_multi_in_beam_rate": rate}


def test_a_beam_that_reaches_multi_fragment_answers_is_a_ranking_problem() -> None:
    """The must-pass case, and the one actually measured: 96.3%."""
    assert beam_fragment_audit.is_ranking(_report(0.963))


def test_a_beam_that_never_reaches_them_is_still_truncated() -> None:
    """The pre-fix shape: the search does not explore past the first fragment."""
    assert not beam_fragment_audit.is_ranking(_report(0.04))


def test_the_threshold_is_reachable_from_both_sides() -> None:
    """A bar nothing can cross, or nothing can fail, decides nothing.

    `gate_health()` was stuck on FAIL for every cell while looking conservative, so a threshold is
    pinned here as crossable in both directions rather than assumed to be.
    """
    bar = beam_fragment_audit.RANKING_NOT_TRUNCATION

    assert 0.0 < bar < 1.0, f"a bar at {bar} cannot be crossed in both directions"
    assert beam_fragment_audit.is_ranking(_report(bar)), "the bar itself must count as ranking"
    assert not beam_fragment_audit.is_ranking(_report(bar - 0.01))


def test_truncation_has_its_own_exit_code() -> None:
    """ "Could not run" and "still truncated" must be distinguishable by a caller."""
    assert beam_fragment_audit.TRUNCATED not in (0, 1, 2)


def test_a_missing_checkpoint_is_an_error_not_a_verdict(tmp_path: Path) -> None:
    """§7a: every path is an argument, and a missing input is reported rather than guessed."""
    code = beam_fragment_audit.main(
        [
            "--checkpoint",
            str(tmp_path / "absent.ckpt"),
            "--vocab",
            str(tmp_path / "absent.json"),
            "--reactions",
            str(tmp_path / "absent.parquet"),
            "--check-only",
        ]
    )

    assert code == 2
    assert code != beam_fragment_audit.TRUNCATED
