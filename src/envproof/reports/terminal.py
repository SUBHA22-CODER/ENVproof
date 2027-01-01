"""Plain terminal output. Control characters from the repository are removed."""

from __future__ import annotations

from envproof.models import FixStatus, Report, Severity
from envproof.reports.words import FIX, SEVERITY, STATUS, VERDICT, place
from envproof.sandbox.docker import clean


def to_terminal(report: Report, *, verbose: bool = False) -> str:
    score = f"  {report.score}/100" if report.score is not None else ""
    lines = ["", f"ENVPROOF  {report.project}", f"{VERDICT[report.verdict].upper()}{score}", report.verdict_reason, ""]
    width = max((len(c.title) for c in report.checks), default=0)
    lines += [f"  {c.title:<{width}}  {STATUS[c.status]:<12}  {c.detail}" for c in report.checks]
    shown = [f for f in report.active() if verbose or f.severity is not Severity.INFO]
    for finding in shown:
        lines += ["", f"{SEVERITY[finding.severity].upper()}  {finding.title}  ({finding.confidence.value})"]
        for evidence in finding.evidence:
            where = f"  {place(evidence)}" if evidence.file else ""
            lines.append(f"    {evidence.detail}{where}")
        if finding.fix:
            lines.append(f"  Fix: {finding.fix.summary}")
            lines += [f"    {line}" for line in (finding.fix.snippet or "").splitlines()]
            if finding.fix.status is not FixStatus.SUGGESTED:
                lines.append(f"    {FIX[finding.fix.status]}.")
    hidden = len(report.active()) - len(shown)
    if hidden:
        lines += ["", f"{hidden} note(s) hidden. Use --verbose to see them."]
    suppressed = sum(f.suppressed for f in report.findings)
    if suppressed:
        lines += ["", f"{suppressed} finding(s) suppressed by configuration."]
    if verbose:
        lines += ["", *(f"Note: {note}" for note in report.notes)]
    lines += ["", f"Finished in {report.duration_seconds:.0f} s."]
    return clean("\n".join(lines))
