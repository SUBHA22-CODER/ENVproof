"""Markdown for pull-request comments."""

from __future__ import annotations

import re

from envproof.models import Finding, FixStatus, Report, Severity
from envproof.reports.words import FIX, SEVERITY, STATUS, VERDICT, place

MARKER = "<!-- envproof-report -->"
MAX_LENGTH = 60_000  # GitHub rejects comments above 65,536 characters
MAX_FINDINGS = 25


def text(value: str) -> str:
    """Escape untrusted text so it cannot add markup, links, images or mentions."""
    value = re.sub(r"\s+", " ", value).strip()[:400]
    value = value.replace("&", "&amp;")
    value = re.sub(r"([\\`*_{}\[\]()#+!|~>])", r"\\\1", value).replace("<", "&lt;")
    value = re.sub(r"(https?|ftp):", r"\1&#58;", value, flags=re.I)
    return value.replace("www.", "www&#46;").replace("@", "@\u200b")


def code(value: str) -> str:
    """Inline code that its content cannot close."""
    value = re.sub(r"\s+", " ", value).strip()[:400].replace("|", "¦")
    longest = max((len(run) for run in re.findall(r"`+", value)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if value.startswith("`") or value.endswith("`") or not value else ""
    return f"{fence}{pad}{value}{pad}{fence}"


def block(value: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", value)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{value[:2000]}\n{fence}"


def to_markdown(report: Report, *, link: str | None = None) -> str:
    score = f" · {report.score}/100" if report.score is not None else ""
    lines = [MARKER, f"### ENVPROOF: {VERDICT[report.verdict]}{score}", "", text(report.verdict_reason), ""]
    lines += ["| Check | Result | Detail |", "|---|---|---|"]
    lines += [f"| {text(c.title)} | {STATUS[c.status]} | {text(c.detail)} |" for c in report.checks]
    important = [f for f in report.active() if f.severity is not Severity.INFO]
    notes = report.active(Severity.INFO)
    if important:
        lines += ["", "#### What to fix", ""]
        for finding in important[:MAX_FINDINGS]:
            lines += _finding(finding)
        if len(important) > MAX_FINDINGS:
            lines += [f"{len(important) - MAX_FINDINGS} more are in the full report.", ""]
    if notes:
        lines += ["", f"<details><summary>{len(notes)} note(s)</summary>", ""]
        lines += [f"- {text(f.title)}" for f in notes[:MAX_FINDINGS]]
        lines += ["", "</details>"]
    suppressed = [f for f in report.findings if f.suppressed]
    if suppressed:
        names = ", ".join(code(f.key) for f in suppressed[:10])
        lines += ["", f"{len(suppressed)} finding(s) suppressed by configuration: {names}"]
    commit = f" on {code(report.commit[:12])}" if report.commit else ""
    lines += ["", f"<sub>ENVPROOF {report.tool_version}{commit}, {report.duration_seconds:.0f} s</sub>"]
    if link:
        lines += ["", f"[Full report]({link})"]
    result = "\n".join(lines)
    return result if len(result) <= MAX_LENGTH else result[:MAX_LENGTH] + "\n\nReport shortened."


def _finding(finding: Finding) -> list[str]:
    lines = [f"**{SEVERITY[finding.severity]}: {text(finding.title)}** ({finding.confidence.value})", ""]
    for evidence in finding.evidence:
        where = f" at {code(place(evidence))}" if evidence.file else ""
        lines.append(f"- {text(evidence.detail)}{where}")
    if finding.fix:
        status = "" if finding.fix.status is FixStatus.SUGGESTED else f" _{FIX[finding.fix.status]}._"
        lines += ["", f"Fix: {text(finding.fix.summary)}{status}"]
        if finding.fix.snippet:
            lines += ["", block(finding.fix.snippet)]
    return [*lines, ""]
