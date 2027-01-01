"""A self-contained HTML report with no scripts and no external requests."""

from __future__ import annotations

from html import escape

from envproof.models import Finding, Phase, Report
from envproof.reports.words import FIX, SEVERITY, STATUS, VERDICT, place

_STYLE = """
:root{color-scheme:light dark;--ink:#17211c;--soft:#54625a;--line:#d5ddd8;--paper:#fbfcfb;--panel:#f1f5f2;
--passed:#0b6b43;--failed:#a82a1c;--warning:#7d5200;--other:#54625a}
@media(prefers-color-scheme:dark){:root{--ink:#e6ece8;--soft:#a3b1a9;--line:#33403a;--paper:#121815;--panel:#1a221e;
--passed:#62cf9b;--failed:#ff9384;--warning:#e9b95a;--other:#a3b1a9}}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 system-ui,sans-serif}
main{max-width:56rem;margin:auto;padding:2.5rem 1.25rem}h1{font-size:1.75rem;margin:0 0 .25rem}
h2{font-size:1.15rem;margin:2.5rem 0 .75rem}h3{font-size:1rem;margin:0}p{margin:.4rem 0}
.soft{color:var(--soft)}table{width:100%;border-collapse:collapse}
td,th{text-align:left;padding:.5rem .75rem .5rem 0;border-bottom:1px solid var(--line);vertical-align:top}
.passed{color:var(--passed)}.failed,.error{color:var(--failed)}.warning{color:var(--warning)}
.not_verified,.inconclusive,.info{color:var(--other)}.verified{color:var(--passed)}
section.finding{border-top:1px solid var(--line);padding:1rem 0}ul{margin:.4rem 0;padding-left:1.2rem}
code,pre{font-family:ui-monospace,Consolas,monospace;font-size:.875em;overflow-wrap:anywhere}
pre{background:var(--panel);padding:.75rem;overflow:auto;white-space:pre-wrap;margin:.5rem 0}
summary{cursor:pointer;padding:.4rem 0}
"""


def to_html(report: Report) -> str:
    score = f", {report.score}/100" if report.score is not None else ""
    commit = f" at <code>{escape(report.commit[:12])}</code>" if report.commit else ""
    rows = "".join(
        f'<tr><td>{escape(c.title)}</td><td class="{c.status.value}">{STATUS[c.status]}</td>'
        f"<td>{escape(c.detail)}</td></tr>"
        for c in report.checks
    )
    findings = "".join(_finding(f) for f in report.active()) or "<p>No gaps found.</p>"
    deductions = "".join(f"<tr><td>{escape(d.reason)}</td><td>-{d.points}</td></tr>" for d in report.deductions)
    notes = "".join(f"<li>{escape(n)}</li>" for n in report.notes)
    suppressed = "".join(f"<li><code>{escape(f.key)}</code></li>" for f in report.findings if f.suppressed)
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        "<meta http-equiv='Content-Security-Policy' content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        f"<title>ENVPROOF: {escape(report.project)}</title><style>{_STYLE}</style></head><body><main>",
        f"<p class='soft'>{escape(report.project)}{commit}</p>",
        f"<h1 class='{report.verdict.value}'>{VERDICT[report.verdict]}{score}</h1>",
        f"<p>{escape(report.verdict_reason)}</p>",
        "<h2>Checks</h2><table><thead><tr><th>Check</th><th>Result</th><th>Detail</th></tr></thead>",
        f"<tbody>{rows}</tbody></table><h2>Findings</h2>{findings}",
    ]
    if deductions:
        parts.append(f"<h2>Score</h2><table><tbody>{deductions}</tbody></table>")
    if suppressed:
        parts.append(f"<h2>Suppressed by configuration</h2><ul>{suppressed}</ul>")
    if report.phases:
        parts.append("<h2>Commands</h2>" + "".join(_phase(p) for p in report.phases))
    if notes:
        parts.append(f"<h2>Notes</h2><ul>{notes}</ul>")
    parts.append(
        f"<p class='soft'>ENVPROOF {escape(report.tool_version)}, "
        f"{report.started_at:%Y-%m-%d %H:%M} UTC, {report.duration_seconds:.0f} s</p></main></body></html>"
    )
    return "".join(parts)


def _finding(finding: Finding) -> str:
    evidence = "".join(
        f"<li>{escape(e.detail)}" + (f" at <code>{escape(place(e))}</code>" if e.file else "") + "</li>"
        for e in finding.evidence
    )
    fix = ""
    if finding.fix:
        fix = f"<p>{escape(finding.fix.summary)} <span class='soft'>{FIX[finding.fix.status]}.</span></p>"
        if finding.fix.snippet:
            fix += f"<pre>{escape(finding.fix.snippet)}</pre>"
    severity = finding.severity
    return (
        f"<section class='finding'><h3><span class='{severity.value}'>{SEVERITY[severity]}</span>: "
        f"{escape(finding.title)}</h3><p class='soft'>{escape(finding.unit)}, {finding.confidence.value}</p>"
        f"<ul>{evidence}</ul>{fix}</section>"
    )


def _phase(phase: Phase) -> str:
    result = "timed out" if phase.timed_out else f"exit {phase.exit_code}"
    network = "network on" if phase.network else "network off"
    return (
        f"<details><summary><code>{escape(phase.command)}</code> <span class='soft'>{result}, "
        f"{phase.duration_seconds:.1f} s, {network}</span></summary><pre>{escape(phase.output_tail)}</pre></details>"
    )
