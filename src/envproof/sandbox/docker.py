"""A thin, hardened wrapper around the Docker CLI."""

from __future__ import annotations

import hashlib
import logging
import re
import subprocess
import threading
import time
import uuid
from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import IO

from envproof.errors import SandboxError

logger = logging.getLogger(__name__)

UID = 10001
ROOT = "/envproof"
WORK = f"{ROOT}/work"
LABEL = "dev.envproof.sandbox"
NETWORK = "envproof-sandbox"
OFFLINE = "envproof-offline"
# As short as /tmp, because the length of a socket path is limited.
MEMORY_TMP = "/ram"
OUTPUT_LIMIT = 64 * 1024
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class Limits:
    memory: str = "2g"
    cpus: str = "2"
    processes: int = 512
    file_bytes: int = 2 * 1024**3


@dataclass(frozen=True)
class Result:
    exit_code: int | None
    output: str
    duration: float
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


def _run(
    args: Sequence[str], *, stdin: bytes | None = None, timeout: float = 120
) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(["docker", *args], input=stdin, capture_output=True, timeout=timeout, check=False)
    except FileNotFoundError as error:
        raise SandboxError("Docker is not installed or not on PATH.") from error
    except subprocess.TimeoutExpired as error:
        raise SandboxError(f"docker {args[0]} did not finish within {timeout:.0f} s.") from error


def _checked(args: Sequence[str], *, stdin: bytes | None = None, timeout: float = 120) -> str:
    result = _run(args, stdin=stdin, timeout=timeout)
    if result.returncode != 0:
        message = clean(result.stderr.decode("utf-8", "replace")).strip().splitlines()
        raise SandboxError(f"docker {args[0]} failed: {message[-1] if message else 'no output'}")
    return result.stdout.decode("utf-8", "replace").strip()


def clean(text: str) -> str:
    """Drop terminal control sequences from untrusted output."""
    return _ANSI.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))


def available() -> bool:
    try:
        return _run(["version", "--format", "{{.Server.Version}}"], timeout=20).returncode == 0
    except SandboxError:
        return False


def ensure_image(image: str) -> str:
    """Make the image present and return its content digest or id."""
    template = "{{if .RepoDigests}}{{index .RepoDigests 0}}{{else}}{{.Id}}{{end}}"
    found = _run(["image", "inspect", image, "--format", template])
    if found.returncode != 0:
        _checked(["pull", "--quiet", image], timeout=600)
        found = _run(["image", "inspect", image, "--format", template])
    return found.stdout.decode().strip()


def image_with_packages(image: str, packages: Sequence[str]) -> str:
    """Build, or reuse, an image that adds the system packages the repository declares."""
    if not packages:
        return image
    names = " ".join(sorted(packages))  # validated as Debian package names by Config
    tag = "envproof-base:" + hashlib.sha256(f"{image}\n{names}".encode()).hexdigest()[:20]
    if _run(["image", "inspect", tag]).returncode == 0:
        return tag
    dockerfile = (
        f"FROM {image}\nUSER root\nRUN apt-get update && "
        f"apt-get install -y --no-install-recommends {names} && rm -rf /var/lib/apt/lists/*\n"
    )
    _checked(["build", "--quiet", "--tag", tag, "-"], stdin=dockerfile.encode(), timeout=600)
    return tag


def ensure_networks() -> None:
    """Two bridges on which sandboxes cannot reach one another. The offline one leads nowhere.

    Tests run on the offline bridge and not without any, because with no interface at all even looking up "localhost"
    fails, which breaks test suites that work on every real machine.
    """
    bridge = "com.docker.network.bridge"
    isolated = ["--opt", f"{bridge}.enable_icc=false"]
    _ensure_network(NETWORK, isolated)
    offline = [*isolated, "--internal"]
    # Without a gateway address the host itself is out of reach too. Docker before 28 does not know this option.
    _ensure_network(OFFLINE, [*offline, "--opt", f"{bridge}.gateway_mode_ipv4=isolated"], offline)


def _ensure_network(name: str, *attempts: list[str]) -> None:
    def exists() -> bool:
        return _run(["network", "inspect", name]).returncode == 0

    if exists():
        return
    for options in attempts:
        created = _run(["network", "create", "--label", f"{LABEL}=1", *options, name])
        if created.returncode == 0 or exists():
            return
    raise SandboxError("Could not create the sandbox network.")


def sweep(older_than_seconds: int) -> int:
    """Remove sandboxes left by a crashed process."""
    listing = _checked(["ps", "-a", "--filter", f"label={LABEL}", "--format", f'{{{{.ID}}}} {{{{.Label "{LABEL}"}}}}'])
    removed = 0
    for line in listing.splitlines():
        identifier, _, created = line.partition(" ")
        if created.isdigit() and time.time() - int(created) > older_than_seconds:
            removed += _run(["rm", "--force", "--volumes", identifier]).returncode == 0
    return removed


class Sandbox:
    """One disposable container. Nothing on the host is mounted into it."""

    def __init__(self, image: str, limits: Limits, environment: Mapping[str, str], lifetime: int) -> None:
        self.image, self.limits, self.environment, self.lifetime = image, limits, dict(environment), lifetime
        self.name = f"envproof-{uuid.uuid4().hex[:16]}"
        self.networked = False

    def __enter__(self) -> Sandbox:
        ensure_networks()
        limits = self.limits
        command = [
            "create", "--name", self.name, "--label", f"{LABEL}={int(time.time())}", "--init",
            "--user", f"{UID}:{UID}", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--pids-limit", str(limits.processes), "--memory", limits.memory, "--memory-swap", limits.memory,
            "--cpus", limits.cpus, "--ulimit", f"fsize={limits.file_bytes}", "--ulimit", "core=0",
            "--tmpfs", f"{MEMORY_TMP}:rw,exec,nosuid,nodev,size=1g,mode=1777",
            # Docker networks are IPv4 by default. IPv6 on the loopback alone confuses programs that look up localhost.
            "--sysctl", "net.ipv6.conf.lo.disable_ipv6=1", "--network", NETWORK,
            "--workdir", "/", "--entrypoint", "sleep",
        ]  # fmt: skip
        for name, value in self.environment.items():
            command += ["--env", f"{name}={value}"]
        # The container stops by itself if this process dies.
        _checked([*command, self.image, str(self.lifetime)])
        self.networked = True
        return self

    def start(self, *archives: bytes) -> None:
        for archive in archives:
            _checked(["cp", "-", f"{self.name}:/"], stdin=archive, timeout=300)
        _checked(["start", self.name])
        # Programs look up their own user, and on a real machine that works.
        account = f"envproof:x:{UID}:{UID}::{ROOT}/home:/bin/sh"
        names = f"echo {account} >> /etc/passwd; echo envproof:x:{UID}: >> /etc/group"
        _run(["exec", "--user", "0", self.name, "sh", "-c", names])

    def set_network(self, enabled: bool) -> None:
        if enabled != self.networked:
            old, new = (OFFLINE, NETWORK) if enabled else (NETWORK, OFFLINE)
            _checked(["network", "disconnect", old, self.name])
            _checked(["network", "connect", new, self.name])
            self.networked = enabled

    def run(self, command: str, *, cwd: str, timeout: float, env: Mapping[str, str] | None = None) -> Result:
        """Run a shell command. After a timeout the sandbox is stopped and cannot be used again."""
        args = ["docker", "exec", "--workdir", cwd]
        for name, value in (env or {}).items():
            args += ["--env", f"{name}={value}"]
        started = time.monotonic()
        process = subprocess.Popen(
            [*args, self.name, "sh", "-c", command],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        tail = _Tail(process.stdout)
        try:
            code: int | None = process.wait(timeout=timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            code, timed_out = None, True
            _run(["kill", self.name])
            process.kill()
            process.wait()
        return Result(code, clean(tail.text()), time.monotonic() - started, timed_out)

    def read(self, command: str, limit: int = 32 * 1024 * 1024) -> str:
        """Return the standard output of a trusted helper command, bounded in size."""
        result = _run(["exec", self.name, "sh", "-c", f"{{ {command}; }} | head -c {limit}"], timeout=120)
        return result.stdout.decode("utf-8", "replace")

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        try:
            _run(["rm", "--force", "--volumes", self.name])
        except SandboxError as failure:
            logger.warning("Could not remove %s: %s", self.name, failure)


class _Tail:
    """Drain a pipe in the background and keep only its end, so output cannot exhaust memory."""

    def __init__(self, stream: IO[bytes] | None) -> None:
        self._chunks: deque[bytes] = deque()
        self._size = 0
        self._dropped = False
        self._stream = stream
        self._thread = threading.Thread(target=self._drain, daemon=True)
        self._thread.start()

    def _drain(self) -> None:
        if self._stream is None:
            return
        while chunk := self._stream.read1(65536):  # type: ignore[attr-defined]
            self._chunks.append(chunk)
            self._size += len(chunk)
            while self._size - len(self._chunks[0]) >= OUTPUT_LIMIT:
                self._size -= len(self._chunks.popleft())
                self._dropped = True

    def text(self) -> str:
        self._thread.join(timeout=10)
        data = b"".join(self._chunks)
        if self._dropped or len(data) > OUTPUT_LIMIT:
            return "[earlier output omitted]\n" + data[-OUTPUT_LIMIT:].decode("utf-8", "replace")
        return data.decode("utf-8", "replace")
