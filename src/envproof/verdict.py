"""Turn findings and phase outcomes into checks, a verdict and a score."""

from __future__ import annotations

from collections.abc import Callable

from envproof.facts import UnitFacts
from envproof.models import Check, CheckStatus, Code, Deduction, Finding, Severity, Verdict

ERROR_POINTS, WARNING_POINTS, WARNING_LIMIT = 20, 5, 25
PHASE_POINTS = {Code.INSTALL_FAILED: 40, Code.BUILD_FAILED: 30, Code.TESTS_FAILED: 30}
FAILED_CAP = 69

_DEPENDENCY = {
    Code.MISSING_DEPENDENCY,
    Code.TRANSITIVE_DEPENDENCY,
    Code.DEV_DEPENDENCY_IN_RUNTIME,
    Code.MISSING_MANIFEST,
}
_ENVIRONMENT = {Code.UNDOCUMENTED_ENV_VAR, Code.ENV_FILE_COMMITTED}
_MACHINE = {Code.MISSING_SYSTEM_TOOL, Code.MISSING_FILE, Code.MACHINE_SPECIFIC_PATH, Code.NETWORK_DURING_TESTS}
_LOCK = {Code.LOCKFILE_MISSING, Code.LOCKFILE_OUT_OF_SYNC}


def checks(units: list[UnitFacts], findings: list[Finding], files: int) -> list[Check]:
    result = [Check(id="checkout", title="Clean checkout", status=CheckStatus.PASSED, detail=f"{files} files")]
    result.append(_phase("install", "Fresh install", units, lambda u: u.room.installed if u.room else None))
    nothing = "" if units else "No project was found"
    locked = all(u.declared.lockfiles for u in units)
    result.append(_from_findings("dependencies", "Dependencies declared", findings, _DEPENDENCY, nothing))
    result.append(_from_findings("lockfile", "Lockfile", findings, _LOCK, nothing or ("" if locked else "No lockfile")))
    result.append(_from_findings("environment", "Environment variables", findings, _ENVIRONMENT, nothing))
    tried = all(u.room and u.room.tested is not None for u in units)
    untried = nothing or ("" if tried else "Needs the tests to run")
    result.append(_from_findings("machine", "No machine-specific needs", findings, _MACHINE, untried))
    if any(u.plan.build for u in units):
        result.append(_phase("build", "Build", units, lambda u: u.room.built if u.room else None))
    result.append(_phase("tests", "Tests", units, lambda u: u.room.tested if u.room else None))
    return result


def _phase(identifier: str, title: str, units: list[UnitFacts], outcome: Callable[[UnitFacts], bool | None]) -> Check:
    outcomes = {u.unit.label: outcome(u) for u in units}
    failed = [name for name, ok in outcomes.items() if ok is False]
    unknown = [name for name, ok in outcomes.items() if ok is None]
    if identifier == "build":
        unknown = [u.unit.label for u in units if u.plan.build and outcomes[u.unit.label] is None]
    if failed:
        return Check(id=identifier, title=title, status=CheckStatus.FAILED, detail=f"Failed for {', '.join(failed)}")
    if unknown or not outcomes:
        detail = f"Did not run for {', '.join(unknown)}" if unknown else "Nothing to run"
        return Check(id=identifier, title=title, status=CheckStatus.NOT_VERIFIED, detail=detail)
    return Check(id=identifier, title=title, status=CheckStatus.PASSED, detail=", ".join(outcomes))


def _from_findings(identifier: str, title: str, findings: list[Finding], codes: set[Code], unchecked: str) -> Check:
    """``unchecked`` says why the absence of findings means nothing, and is empty when it does mean something."""
    relevant = [f for f in findings if f.code in codes and not f.suppressed and f.severity is not Severity.INFO]
    if unchecked and not relevant:
        return Check(id=identifier, title=title, status=CheckStatus.NOT_VERIFIED, detail=unchecked)
    status = CheckStatus.PASSED
    if relevant:
        errors = any(f.severity is Severity.ERROR for f in relevant)
        status = CheckStatus.FAILED if errors else CheckStatus.WARNING
    detail = f"{len(relevant)} gap{'s' if len(relevant) != 1 else ''}" if relevant else "No gap found"
    return Check(id=identifier, title=title, status=status, detail=detail)


def decide(units: list[UnitFacts], findings: list[Finding], skipped: int) -> tuple[Verdict, str]:
    """Phase failures always count. Suppressing a finding cannot turn them into a pass."""
    if not units:
        return Verdict.INCONCLUSIVE, "No Python or Node project was found."
    rooms = [u.room for u in units if u.room]
    for room in rooms:
        if room.installed is False:
            return Verdict.FAILED, "The declared install does not work on a clean machine."
        if room.built is False:
            return Verdict.FAILED, "The build does not work on a clean machine."
    errors = [f for f in findings if f.severity is Severity.ERROR and not f.suppressed]
    gaps = [f for f in errors if f.code not in PHASE_POINTS]
    if gaps:
        more = f" and {len(gaps) - 1} more" if len(gaps) > 1 else ""
        return Verdict.FAILED, f"{gaps[0].title}{more}."
    failed = [r for r in rooms if r.tested is False]
    if any(not r.blocked for r in failed):
        return Verdict.FAILED, "The tests fail on a clean machine."
    if failed:
        return Verdict.INCONCLUSIVE, f"The tests failed, but {failed[0].blocked}."
    for room in rooms:
        if room.interrupted:
            return Verdict.INCONCLUSIVE, f"The check could not finish: {room.interrupted}."
    if len(rooms) < len(units):
        return Verdict.INCONCLUSIVE, "The clean room did not run, so only static checks were made."
    if any(r.tested is None for r in rooms):
        return Verdict.INCONCLUSIVE, "It installs cleanly, but there are no tests to show that it works."
    if skipped:
        return Verdict.INCONCLUSIVE, f"{skipped} project(s) in this repository were not checked."
    return Verdict.VERIFIED, "It installs and passes its tests from a clean state."


def score(verdict: Verdict, findings: list[Finding]) -> tuple[int | None, list[Deduction]]:
    if verdict is Verdict.INCONCLUSIVE:
        return None, []
    deductions: list[Deduction] = []
    warnings = 0
    for finding in findings:
        if finding.suppressed or finding.severity is Severity.INFO:
            continue
        points = PHASE_POINTS.get(finding.code, ERROR_POINTS)
        if finding.severity is Severity.WARNING:
            points = min(WARNING_POINTS, WARNING_LIMIT - warnings)
            warnings += points
        if points:
            deductions.append(Deduction(reason=finding.title, points=points))
    value = max(0, 100 - sum(d.points for d in deductions))
    if verdict is Verdict.FAILED and value > FAILED_CAP:
        deductions.append(Deduction(reason="A failed check cannot score above 69", points=value - FAILED_CAP))
        value = FAILED_CAP
    return value, deductions
