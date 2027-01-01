"""Take one unit through install, build and test in a clean room."""

from __future__ import annotations

import io
import json
import re
import shlex
import tarfile
from collections.abc import Callable, Iterable
from importlib import resources
from typing import Any

from envproof.analysis.mapping import guess_package, normalise
from envproof.config import Config
from envproof.facts import CleanRoom, Event, Probe, Repair, UnitFacts
from envproof.models import FixStatus, Phase
from envproof.sandbox.docker import (
    MEMORY_TMP,
    ROOT,
    UID,
    WORK,
    Limits,
    Result,
    Sandbox,
    ensure_image,
    image_with_packages,
)
from envproof.source import SourceTree

MAX_REPAIR_ROUNDS = 3
MAX_EVENTS = 50_000
Progress = Callable[[str], None]
Missing = Callable[[UnitFacts], list[str]]
Blocker = Callable[[UnitFacts], str | None]

_OUTAGE = re.compile(
    r"Temporary failure in name resolution|EAI_AGAIN|ETIMEDOUT|ECONNRESET|Read timed out|Network is unreachable"
    r"|ConnectTimeoutError|network timeout|Failed to establish a new connection|50[0234] (Server Error|Bad Gateway)",
)


def run(
    facts: UnitFacts,
    tree: SourceTree,
    config: Config,
    limits: Limits,
    missing: Missing,
    blocker: Blocker,
    say: Progress,
) -> None:
    """Fill ``facts.room``. Raises SandboxError only when the sandbox itself is at fault."""
    plan, unit, room = facts.plan, facts.unit, CleanRoom()
    facts.room = room
    say(f"{unit.label}: preparing {plan.image}")
    room.image_digest = ensure_image(plan.image)
    image = image_with_packages(plan.image, config.system_packages)
    lifetime = (config.install_timeout + config.test_timeout) * 3 + 600
    with Sandbox(image, limits, plan.environment, lifetime) as sandbox:
        sandbox.start(tree.tar(WORK.lstrip("/"), UID, _directories()), _observer_archive())
        _Session(facts, room, sandbox, config, missing, blocker, say).run()


def _directories() -> list[str]:
    base = ROOT.lstrip("/")
    return [f"{base}/home", f"{base}/trace"]


def _observer_archive() -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name in ("sitecustomize.py", "observe.cjs", "probe.py", "probe.cjs"):
            data = resources.files("envproof.sandbox.observers").joinpath(name).read_bytes().replace(b"\r\n", b"\n")
            # Owned by root, so the code under test cannot rewrite its observer.
            folder = "observer" if name in ("sitecustomize.py", "observe.cjs") else "probe"
            info = tarfile.TarInfo(f"{ROOT.lstrip('/')}/{folder}/{name}")
            info.size, info.mode = len(data), 0o444
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


_RAN = re.compile(
    r"\b[1-9]\d* (?:tests? )?pass(?:ed|ing)?\b|\bRan [1-9]\d* tests?\b"
    r"|\bpass(?:ed)?:? +[1-9]\d*\b|^\s*ok [1-9]\d*\b|[✔✓]",
    re.I | re.M,
)
_EMPTY = re.compile(
    r"no tests ran|\bRan 0 tests\b|no test(?:s| files?| suites?) found|\b0 passing\b|collected 0 items"
    r"|^(?:#|ℹ) tests 0$"  # noqa: RUF001
    r"|^Tests: +\d+ skipped, \d+ total|^=+ \d+ skipped(?:, \d+ \w+)* in ",
    re.I | re.M,
)


def ran_nothing(output: str) -> bool:
    """A test command can succeed without running a test. That shows nothing about the repository."""
    unittest = re.search(r"\bRan (\d+) tests? in [\s\S]{0,200}^OK \(skipped=(\d+)\)", output, re.M)
    if unittest and unittest[1] == unittest[2]:
        return True
    return bool(_EMPTY.search(output)) and not _RAN.search(output)


class _Session:
    def __init__(
        self,
        facts: UnitFacts,
        room: CleanRoom,
        sandbox: Sandbox,
        config: Config,
        missing: Missing,
        blocker: Blocker,
        say: Progress,
    ) -> None:
        self.facts, self.room, self.sandbox, self.config = facts, room, sandbox, config
        self.missing, self.blocker, self.say = missing, blocker, say
        directory = facts.unit.directory
        self.cwd = WORK if directory in ("", ".") else f"{WORK}/{directory}"
        self.python = facts.unit.ecosystem == "python"

    def run(self) -> None:
        plan, room = self.facts.plan, self.room
        if plan.prepare and not self._phase("prepare", plan.prepare, self.config.install_timeout).ok:
            room.interrupted = "the sandbox could not be prepared"
            return
        self._install()
        if room.interrupted:
            return
        room.probe = self._probe()
        if room.installed is False:
            return
        if plan.build:
            result = self._phase("build", plan.build, self.config.install_timeout, observed=True)
            room.built = None if room.interrupted else result.ok
            room.events = self._events()
            if room.interrupted or not result.ok:
                return
        if plan.test:
            self._test("test")
        if not room.interrupted:
            self._repair()

    def _phase(self, name: str, command: str, timeout: int, *, observed: bool = False) -> Result:
        self.say(f"{self.facts.unit.label}: {name}: {command}")
        env = dict(self.config.env)
        if name.startswith("test"):
            # Tests that write many small files or databases run several times faster in memory.
            env.setdefault("TMPDIR", MEMORY_TMP)
        if observed and not self.python:
            env["NODE_OPTIONS"] = f"--require {ROOT}/observer/observe.cjs"
        result = self.sandbox.run(command, cwd=self.cwd, timeout=timeout, env=env)
        output = result.output
        for value in self.config.env.values():
            if len(value) >= 6:
                output = output.replace(value, "[value hidden]")
        self.room.phases.append(
            Phase(
                unit=self.facts.unit.id,
                name=name,
                command=command,
                exit_code=result.exit_code,
                duration_seconds=round(result.duration, 2),
                timed_out=result.timed_out,
                network=self.sandbox.networked,
                output_tail=output[-20_000:],
            )
        )
        if result.timed_out:
            self.room.interrupted = f"{name} exceeded its {timeout} s limit"
        elif result.exit_code == 137:
            self.room.interrupted = f"{name} was killed, most likely by the memory limit"
        return result

    def _install(self) -> None:
        self.room.installed = None
        for command in self.facts.plan.install:
            result = self._phase("install", command, self.config.install_timeout)
            if not result.ok and not self.room.interrupted and _OUTAGE.search(result.output):
                result = self._phase("install", command, self.config.install_timeout)
                if not result.ok and _OUTAGE.search(result.output):
                    self.room.interrupted = "a package registry could not be reached"
            if self.room.interrupted:
                return
            if not result.ok:
                self.room.installed = False
                return
        self.room.installed = True

    def _test(self, name: str) -> bool:
        self.sandbox.set_network(self.config.test_network)
        result = self._phase(name, str(self.facts.plan.test), self.config.test_timeout, observed=True)
        # A repaired run reaches code the first run could not, so its observations count too.
        self.room.test_events += self._events()
        if name == "test":
            # Exit code 5 is how pytest and unittest say that they collected nothing.
            nothing = (self.python and result.exit_code == 5) or (result.ok and ran_nothing(result.output))
            self.room.tests_counted = bool(_RAN.search(result.output))
            self.room.tested = None if nothing or self.room.interrupted else result.ok
            short = result.duration * 3 < self.config.test_timeout
            if self.room.tested is False and short and not self.missing(self.facts) and not self.blocker(self.facts):
                again = self._phase("test again", str(self.facts.plan.test), self.config.test_timeout, observed=True)
                self.room.test_events += self._events()
                self.room.flaky = again.ok
                if self.room.interrupted:
                    self._forgive()
        return result.ok

    def _repair(self) -> None:
        """Add the packages that appear to be missing, then see whether the tests pass."""
        room = self.room
        for _ in range(MAX_REPAIR_ROUNDS):
            modules = [m for m in self.missing(self.facts) if m not in room.repairs]
            if not modules:
                return
            self.sandbox.set_network(True)
            packages = {m: guess_package(m)[0] if self.python else m for m in modules}
            for package in packages.values():
                command = ("pip install " if self.python else "npm install --no-save ") + shlex.quote(package)
                self._phase("repair", command, self.config.install_timeout)
                if room.interrupted:
                    self._forgive()
                    return
            probe = self._probe(modules)
            versions = {normalise(n) if self.python else n: v for n, v in probe.installed.items()}
            for module, package in packages.items():
                owners = probe.owners.get(module, [])
                name = next((o for o in owners if normalise(o) == normalise(package)), package)
                works = probe.resolves.get(module, False)
                version = versions.get(normalise(name) if self.python else name) if works else None
                room.repairs[module] = Repair(name, version, FixStatus.RESOLVES if works else FixStatus.SUGGESTED)
            # Another run can only help when the first one complained about one of these modules.
            named = any(re.search(rf"\b{re.escape(m)}\b", room.output("test", "test with fixes")) for m in modules)
            if room.tested is False and named:
                room.repaired_tests = self._test("test with fixes")
                if room.interrupted:
                    self._forgive()
                    return
                if room.repaired_tests:
                    for repair in room.repairs.values():
                        if repair.status is FixStatus.RESOLVES:
                            repair.status = FixStatus.PROVEN
                    return

    def _forgive(self) -> None:
        """A limit hit while trying out a fix does not undo what was already established."""
        self.room.interrupted = None

    def _probe(self, modules: Iterable[str] | None = None) -> Probe:
        if modules is None:
            modules = {u.module.split(".")[0] if self.python else u.module for u in self.facts.static.imports}
        names = [m for m in modules if re.fullmatch(r"[\w@./~-]+", m) and not m.startswith((".", "/"))]
        if not self.python:
            names = sorted({package_name(n) for n in names})
        script = f"python {ROOT}/probe/probe.py" if self.python else f"node {ROOT}/probe/probe.cjs"
        stdin = "\\n".join(sorted(names))
        command = f"cd {shlex.quote(self.cwd)} && printf '{stdin}\\n' | env -u NODE_OPTIONS {script}"
        try:
            data = json.loads(self.sandbox.read(command))
        except (json.JSONDecodeError, RecursionError):
            return Probe()
        return _parse_probe(data if isinstance(data, dict) else {})

    def _events(self) -> list[Event]:
        """Read and clear the trace."""
        text = self.sandbox.read(f"cat {ROOT}/trace/*.jsonl 2>/dev/null; rm -f {ROOT}/trace/*.jsonl")
        events: list[Event] = []
        for line in text.splitlines()[:MAX_EVENTS]:
            try:
                data = json.loads(line)
            except (json.JSONDecodeError, RecursionError):
                continue
            if isinstance(data, dict) and (event := _parse_event(data)):
                events.append(event)
        return events


def _parse_event(data: dict[str, Any]) -> Event | None:
    fields = {
        "import": ("module", "ok"), "env": ("name", "present"), "exec": ("program", "found"),
        "missing_file": ("path", None), "network": ("host", None),
    }  # fmt: skip
    kind = data.get("kind")
    if not isinstance(kind, str) or kind not in fields:
        return None
    key, flag = fields[kind]
    name, line = data.get(key), data.get("line")
    if not isinstance(name, str):
        return None
    ok = bool(data.get(flag)) if flag else False
    return Event(kind, name[:300], str(data.get("file", ""))[:300], line if isinstance(line, int) else 0, ok)


def _parse_probe(data: dict[str, Any]) -> Probe:
    def strings(value: Any) -> dict[str, str]:
        return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}

    owners = data.get("owners")
    installed = strings(data.get("installed"))
    resolves = data.get("resolves")
    return Probe(
        version=str(data.get("version", "")),
        installed=installed,
        owners={str(k): [str(i) for i in v] for k, v in owners.items()} if isinstance(owners, dict) else {},
        resolves={str(k): bool(v) for k, v in resolves.items()} if isinstance(resolves, dict) else {},
        standard=frozenset(str(s) for s in data.get("stdlib") or data.get("builtin") or ()),
        count=data["count"] if isinstance(data.get("count"), int) else len(installed),
    )


def package_name(specifier: str) -> str:
    """``@scope/name/path`` to ``@scope/name``."""
    return "/".join(specifier.split("/")[: 2 if specifier.startswith("@") else 1])
