from __future__ import annotations

from envproof.models import CheckStatus, Evidence, FixStatus, Severity, Verdict

VERDICT = {Verdict.VERIFIED: "Verified", Verdict.FAILED: "Failed", Verdict.INCONCLUSIVE: "Inconclusive"}
STATUS = {
    CheckStatus.PASSED: "Passed",
    CheckStatus.FAILED: "Failed",
    CheckStatus.WARNING: "Warning",
    CheckStatus.NOT_VERIFIED: "Not verified",
}
FIX = {
    FixStatus.SUGGESTED: "Suggested, not tested",
    FixStatus.RESOLVES: "Tested: it provides the module",
    FixStatus.PROVEN: "Proven: the tests pass with it",
}
SEVERITY = {Severity.ERROR: "Error", Severity.WARNING: "Warning", Severity.INFO: "Note"}


def place(evidence: Evidence) -> str:
    if not evidence.file:
        return ""
    return f"{evidence.file}:{evidence.line}" if evidence.line else evidence.file
