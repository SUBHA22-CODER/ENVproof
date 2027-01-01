from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Scope(StrEnum):
    RUNTIME = "runtime"
    DEV = "dev"
    OPTIONAL = "optional"


@dataclass(frozen=True)
class Dependency:
    name: str  # normalised
    scope: Scope
    file: str
    specifier: str = ""
    group: str | None = None


@dataclass
class Declared:
    """Everything one project directory declares. Paths are relative to the repository root."""

    dependencies: list[Dependency] = field(default_factory=list)
    manifests: list[str] = field(default_factory=list)
    lockfiles: list[str] = field(default_factory=list)
    project_name: str | None = None
    runtime_constraint: str | None = None
    runtime_source: str | None = None
    problems: list[str] = field(default_factory=list)
    tool_requirements: list[str] = field(default_factory=list)  # from tox or hatch environments
    dependency_groups: set[str] = field(default_factory=set)  # PEP 735 names, which are not extras

    def names(self, *scopes: Scope) -> set[str]:
        return {d.name for d in self.dependencies if not scopes or d.scope in scopes}

    def find(self, name: str) -> Dependency | None:
        return next((d for d in self.dependencies if d.name == name), None)


def join(directory: str, name: str) -> str:
    return name if directory in ("", ".") else f"{directory}/{name}"
