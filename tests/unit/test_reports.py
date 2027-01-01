from __future__ import annotations

from datetime import UTC, datetime

from envproof.models import (
    Check,
    CheckStatus,
    Code,
    Confidence,
    Evidence,
    Finding,
    Fix,
    Layer,
    Phase,
    Report,
    Severity,
    Verdict,
)  # fmt: skip
from envproof.reports import markdown, to_html, to_markdown, to_terminal

HOSTILE = "<img src=x onerror=alert(1)> ```\n@everyone [x](https://evil.test) | \x1b[31m `a`"


def report(text=HOSTILE, findings=1, **extra):
    finding = Finding(
        code=Code.MISSING_DEPENDENCY, subject=text, title=text, severity=Severity.ERROR, confidence=Confidence.CONFIRMED,
        unit="python:.", evidence=[Evidence(layer=Layer.STATIC, detail=text, file=text, line=3)],
        fix=Fix(summary=text, snippet=text),
    )  # fmt: skip
    values = {
        "tool_version": "0.1.0", "project": text, "verdict": Verdict.FAILED, "verdict_reason": text, "score": 40,
        "checks": [Check(id="a", title="A", status=CheckStatus.NOT_VERIFIED, detail=text)],
        "findings": [finding] * findings, "notes": [text], "started_at": datetime.now(UTC), "duration_seconds": 2,
        "phases": [Phase(unit="u", name="test", command=text, exit_code=1, duration_seconds=1, network=False,
                         output_tail=text)],
    }  # fmt: skip
    return Report(**(values | extra))


def test_html_escapes_everything():
    page = to_html(report())
    assert "<img" not in page
    assert "<script" not in page
    assert "default-src 'none'" in page


def test_markdown_cannot_be_injected():
    body = to_markdown(report())
    outside = "".join(part for i, part in enumerate(body.split("````")) if i % 2 == 0)
    assert "<img" not in outside
    assert "@everyone" not in outside
    assert "](https" not in outside
    assert body.startswith(markdown.MARKER)


def test_code_spans_cannot_be_closed():
    assert markdown.code("a`b``c") == "```a`b``c```"
    assert markdown.block("```\nx").startswith("````\n")


def test_markdown_stays_below_the_comment_limit():
    assert len(to_markdown(report("y" * 5000, findings=200))) < 65_536


def test_terminal_removes_control_sequences():
    assert "\x1b" not in to_terminal(report(), verbose=True)


def test_suppressed_findings_stay_visible():
    value = report("plain")
    value.findings[0].suppressed = True
    assert "suppressed" in to_markdown(value)
    assert "suppressed" in to_terminal(value)
    assert "Suppressed" in to_html(value)


def test_json_round_trip():
    value = report()
    assert Report.model_validate_json(value.model_dump_json()) == value
