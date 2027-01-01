from __future__ import annotations

from types import SimpleNamespace

import pytest

from envproof.models import CheckStatus, Code, Confidence, Finding, Severity, Verdict
from envproof.verdict import checks, decide, score


def finding(code=Code.MISSING_DEPENDENCY, severity=Severity.ERROR, subject="x", suppressed=False):
    return Finding(
        code=code, subject=subject, title=subject, severity=severity, confidence=Confidence.CONFIRMED, unit="python:.",
        suppressed=suppressed,
    )  # fmt: skip


def unit(installed=True, built=None, tested=True, interrupted=None, build=None, room=True, blocked=None):
    state = SimpleNamespace(installed=installed, built=built, tested=tested, interrupted=interrupted, blocked=blocked)
    return SimpleNamespace(
        room=state if room else None,
        plan=SimpleNamespace(build=build),
        declared=SimpleNamespace(lockfiles=["x.lock"]),
        unit=SimpleNamespace(id="python:.", label="Python"),
    )


def test_only_a_complete_clean_run_is_verified():
    assert decide([unit()], [], 0)[0] is Verdict.VERIFIED


@pytest.mark.parametrize(
    ("units", "findings", "skipped", "expected"),
    [
        ([], [], 0, Verdict.INCONCLUSIVE),
        ([unit(room=False)], [], 0, Verdict.INCONCLUSIVE),
        ([unit(tested=None)], [], 0, Verdict.INCONCLUSIVE),
        ([unit(tested=None, interrupted="test exceeded")], [], 0, Verdict.INCONCLUSIVE),
        ([unit()], [], 2, Verdict.INCONCLUSIVE),
        ([unit(tested=False, blocked="they need network access")], [], 0, Verdict.INCONCLUSIVE),
        ([unit(tested=False, blocked="x"), unit(tested=False)], [], 0, Verdict.FAILED),
        ([unit(tested=False)], [], 0, Verdict.FAILED),
        ([unit(installed=False, tested=None)], [], 0, Verdict.FAILED),
        ([unit(built=False, tested=None)], [], 0, Verdict.FAILED),
        ([unit()], [finding()], 0, Verdict.FAILED),
        ([unit()], [finding(severity=Severity.WARNING)], 0, Verdict.VERIFIED),
        ([unit(), unit(tested=None)], [], 0, Verdict.INCONCLUSIVE),
    ],
)
def test_verdicts(units, findings, skipped, expected):
    assert decide(units, findings, skipped)[0] is expected


def test_suppression_cannot_hide_a_failed_phase():
    hidden = [finding(Code.TESTS_FAILED, suppressed=True)]
    assert decide([unit(tested=False)], hidden, 0)[0] is Verdict.FAILED
    hidden = [finding(Code.INSTALL_FAILED, suppressed=True)]
    assert decide([unit(installed=False)], hidden, 0)[0] is Verdict.FAILED


def test_score_equals_its_itemised_deductions():
    findings = [finding(), finding(Code.INSTALL_FAILED)] + [finding(severity=Severity.WARNING)] * 9
    value, deductions = score(Verdict.FAILED, findings)
    assert value == 100 - sum(d.points for d in deductions) == 15


def test_failed_is_capped_and_inconclusive_has_no_score():
    value, deductions = score(Verdict.FAILED, [finding()])
    assert value == 69 == 100 - sum(d.points for d in deductions)
    assert score(Verdict.INCONCLUSIVE, [finding()]) == (None, [])


def test_steps_that_did_not_run_are_not_shown_as_passed():
    result = {c.id: c.status for c in checks([unit(installed=None, tested=None, build="x")], [], 1)}
    assert result["install"] is result["tests"] is result["build"] is CheckStatus.NOT_VERIFIED


def test_nothing_is_shown_as_passed_without_a_project():
    result = {c.id: c.status for c in checks([], [], 0)}
    assert {k for k, v in result.items() if v is CheckStatus.PASSED} == {"checkout"}
