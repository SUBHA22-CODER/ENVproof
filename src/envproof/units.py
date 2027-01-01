"""Find the projects inside a repository."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal

from envproof.analysis.base import Area, area_of
from envproof.source import SourceTree

Ecosystem = Literal["python", "node"]
MAX_UNITS = 4
_MARKERS = {"type", "main", "module", "types", "typings", "browser", "exports", "sideEffects", "private"}
MAX_DEPTH = 2
_PYTHON = {"pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "requirements.txt"}


@dataclass(frozen=True)
class Unit:
    ecosystem: Ecosystem
    directory: str  # "." for the root

    @property
    def id(self) -> str:
        return f"{self.ecosystem}:{self.directory}"

    @property
    def depth(self) -> int:
        return len(PurePosixPath(self.directory).parts)

    @property
    def label(self) -> str:
        language = {"python": "Python", "node": "Node"}[self.ecosystem]
        return language if self.directory == "." else f"{language} in {self.directory}"


def discover(tree: SourceTree) -> tuple[list[Unit], list[Unit]]:
    """Return the units to check, and those left out because of a limit."""
    found: dict[Ecosystem, set[str]] = {"python": set(), "node": set()}
    for path in tree.files:
        pure = PurePosixPath(path)
        ecosystem: Ecosystem | None = (
            "python" if pure.name in _PYTHON else "node" if pure.name == "package.json" else None
        )
        if ecosystem is None or (len(pure.parts) > 1 and area_of(path, ".") is not Area.SOURCE):
            continue
        if ecosystem == "node" and len(pure.parts) > 1 and not _is_project(tree.read(path)):
            continue
        found[ecosystem].add(str(pure.parent))
    units: list[Unit] = []
    for ecosystem, directories in found.items():
        if "." in directories and _has_workspaces(tree, ecosystem):
            directories.intersection_update({"."})  # the root install covers its members
        units += [Unit(ecosystem, d) for d in directories]
    if not found["python"] and _has_python(tree):
        units.append(Unit("python", "."))  # code with no manifest at all is itself a gap
    units.sort(key=lambda u: (u.depth, u.ecosystem != "python", u.directory))
    near = [u for u in units if u.depth <= MAX_DEPTH]
    return near[:MAX_UNITS], near[MAX_UNITS:] + [u for u in units if u.depth > MAX_DEPTH]


def _is_project(text: str | None) -> bool:
    """False for a package.json that only tells Node how to load the files beside it."""
    try:
        data = json.loads(text or "{}")
    except (json.JSONDecodeError, RecursionError):
        return True
    return not (isinstance(data, dict) and data and set(data) <= _MARKERS)


def _has_workspaces(tree: SourceTree, ecosystem: Ecosystem) -> bool:
    if ecosystem == "python":
        return "[tool.uv.workspace]" in (tree.read("pyproject.toml") or "")
    try:
        data = json.loads(tree.read("package.json") or "{}")
    except (json.JSONDecodeError, RecursionError):
        return False
    return tree.has("pnpm-workspace.yaml") or (isinstance(data, dict) and bool(data.get("workspaces")))


def _has_python(tree: SourceTree) -> bool:
    return any(p.endswith(".py") and area_of(p, ".") is Area.SOURCE for p in tree.files)
