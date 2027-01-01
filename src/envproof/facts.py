"""Everything learned about one unit, gathered before any judgement is made."""

from __future__ import annotations

from dataclasses import dataclass, field

from envproof.analysis.base import StaticFacts
from envproof.manifests.base import Declared
from envproof.models import FixStatus, Phase
from envproof.sandbox.plan import Plan
from envproof.units import Unit


@dataclass(frozen=True)
class Event:
    """One observation made inside the sandbox. Untrusted: the code under test can write these."""

    kind: str
    name: str
    file: str
    line: int
    ok: bool


@dataclass
class Probe:
    version: str = ""
    installed: dict[str, str] = field(default_factory=dict)  # package name to version
    owners: dict[str, list[str]] = field(default_factory=dict)  # Python module to packages
    resolves: dict[str, bool] = field(default_factory=dict)
    standard: frozenset[str] = frozenset()
    count: int = 0


@dataclass
class Repair:
    package: str
    version: str | None
    status: FixStatus


@dataclass
class CleanRoom:
    """Outcome of the sandbox run. None means the step did not run."""

    image_digest: str = ""
    phases: list[Phase] = field(default_factory=list)
    installed: bool | None = None
    built: bool | None = None
    tested: bool | None = None
    flaky: bool = False  # the tests failed, and passed when repeated
    tests_counted: bool = False  # the output says that at least one test ran
    blocked: str | None = None  # why a test failure says nothing about the repository
    interrupted: str | None = None  # a limit or outage that makes the outcome unknowable
    probe: Probe | None = None
    events: list[Event] = field(default_factory=list)
    test_events: list[Event] = field(default_factory=list)
    repairs: dict[str, Repair] = field(default_factory=dict)  # by module
    repaired_tests: bool | None = None

    def phase(self, name: str) -> Phase | None:
        return next((p for p in self.phases if p.name == name), None)

    def output(self, *names: str) -> str:
        return "\n".join(p.output_tail for p in self.phases if p.name in names)


@dataclass
class UnitFacts:
    unit: Unit
    declared: Declared
    static: StaticFacts
    plan: Plan
    room: CleanRoom | None = None
