"""The report contract shared by the CLI, the API and the dashboard."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class Confidence(StrEnum):
    CONFIRMED = "confirmed"
    LIKELY = "likely"
    POSSIBLE = "possible"


class Verdict(StrEnum):
    VERIFIED = "verified"
    FAILED = "failed"
    INCONCLUSIVE = "inconclusive"


class CheckStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    WARNING = "warning"
    NOT_VERIFIED = "not_verified"


class Layer(StrEnum):
    DECLARED = "declared"
    STATIC = "static"
    RUNTIME = "runtime"
    CLEAN_ROOM = "clean_room"


class FixStatus(StrEnum):
    """How far a suggested fix has been checked."""

    SUGGESTED = "suggested"
    RESOLVES = "resolves"  # the package was installed and provides the module
    PROVEN = "proven"  # the tests failed without it and pass with it


class Code(StrEnum):
    MISSING_DEPENDENCY = "missing-dependency"
    TRANSITIVE_DEPENDENCY = "transitive-dependency"
    DEV_DEPENDENCY_IN_RUNTIME = "dev-dependency-in-runtime"
    UNUSED_DEPENDENCY = "unused-dependency"
    MISSING_MANIFEST = "missing-manifest"
    LOCKFILE_MISSING = "lockfile-missing"
    LOCKFILE_OUT_OF_SYNC = "lockfile-out-of-sync"
    RUNTIME_VERSION_UNDECLARED = "runtime-version-undeclared"
    UNDOCUMENTED_ENV_VAR = "undocumented-env-var"
    ENV_FILE_COMMITTED = "env-file-committed"
    MISSING_SYSTEM_TOOL = "missing-system-tool"
    MISSING_FILE = "missing-file"
    MACHINE_SPECIFIC_PATH = "machine-specific-path"
    NETWORK_DURING_TESTS = "network-during-tests"
    INSTALL_FAILED = "install-failed"
    BUILD_FAILED = "build-failed"
    TESTS_FAILED = "tests-failed"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(_Model):
    layer: Layer
    detail: str
    file: str | None = None
    line: int | None = None


class Fix(_Model):
    summary: str
    file: str | None = None
    snippet: str | None = None
    status: FixStatus = FixStatus.SUGGESTED


class Finding(_Model):
    code: Code
    subject: str
    title: str
    severity: Severity
    confidence: Confidence
    unit: str = Field(description="Project directory and ecosystem, for example 'python:.'")
    evidence: list[Evidence] = Field(default_factory=list)
    fix: Fix | None = None
    suppressed: bool = False

    @property
    def key(self) -> str:
        return f"{self.code.value}:{self.subject}"


class Check(_Model):
    id: str
    title: str
    status: CheckStatus
    detail: str


class Phase(_Model):
    unit: str
    name: str
    command: str
    exit_code: int | None
    duration_seconds: float
    timed_out: bool = False
    network: bool
    output_tail: str


class UnitSummary(_Model):
    id: str
    ecosystem: str
    directory: str
    image: str | None = None
    image_digest: str | None = None
    declared: int = 0
    observed: int = 0
    installed: int = 0


class Deduction(_Model):
    reason: str
    points: int


class Report(_Model):
    schema_version: int = SCHEMA_VERSION
    tool_version: str
    project: str
    commit: str | None = None
    verdict: Verdict
    verdict_reason: str
    score: int | None = None
    deductions: list[Deduction] = Field(default_factory=list)
    checks: list[Check] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    units: list[UnitSummary] = Field(default_factory=list)
    phases: list[Phase] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    started_at: datetime
    duration_seconds: float

    def active(self, severity: Severity | None = None) -> list[Finding]:
        return [f for f in self.findings if not f.suppressed and (severity is None or f.severity == severity)]
