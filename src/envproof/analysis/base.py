from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import PurePosixPath


class Area(StrEnum):
    SOURCE = "source"
    TESTS = "tests"
    AUXILIARY = "auxiliary"  # docs, examples, build scripts: code users do not run


class Need(StrEnum):
    REQUIRED = "required"  # runs whenever the file is loaded
    LAZY = "lazy"  # inside a function or condition
    GUARDED = "guarded"  # the code copes when it is absent


@dataclass(frozen=True)
class ImportUse:
    module: str  # Python: dotted path. Node: the specifier as written.
    file: str
    line: int
    area: Area
    need: Need


@dataclass(frozen=True)
class EnvUse:
    name: str
    file: str
    line: int
    area: Area
    required: bool


@dataclass(frozen=True)
class PathUse:
    value: str
    file: str
    line: int


@dataclass
class StaticFacts:
    imports: list[ImportUse] = field(default_factory=list)
    env: list[EnvUse] = field(default_factory=list)
    paths: list[PathUse] = field(default_factory=list)
    unparsed: list[str] = field(default_factory=list)
    files: int = 0


_TEST_DIRS = {"test", "tests", "testing", "__tests__", "spec", "specs", "e2e", "__mocks__"}
_AUX_DIRS = {
    "doc", "docs", "example", "examples", "benchmark", "benchmarks", "bench", "sample", "samples", "demo", "demos",
    "fixtures", "testdata", "scripts", "tools", "vendor", "third_party", "_vendor", "notebooks", "templates", ".github",
    "build",
}  # fmt: skip
_AUX_FILES = {"setup.py", "noxfile.py", "tasks.py", "fabfile.py", "dodo.py", "gulpfile.js", "Gruntfile.js"}


def area_of(path: str, directory: str) -> Area:
    relative = PurePosixPath(path)
    if directory not in ("", "."):
        relative = relative.relative_to(directory)
    folders, name = {p.lower() for p in relative.parts[:-1]}, relative.name
    if folders & _AUX_DIRS or name in _AUX_FILES or ".stories." in name:
        return Area.AUXILIARY
    is_test = re.match(r"test_.*\.py$|.*_test\.py$|conftest\.py$|tests?\.py$", name) or re.search(
        r"\.(test|spec|cy)\.[cm]?[jt]sx?$", name
    )
    if folders & _TEST_DIRS or is_test:
        return Area.TESTS
    if re.search(r"(\.config|rc)\.[cm]?[jt]s$", name):
        return Area.AUXILIARY
    return Area.SOURCE


_PERSONAL_PATH = re.compile(r"^(?:/Users/|/home/|[A-Za-z]:[\\/]+Users[\\/]+)([^/\\]+)[/\\]")
_PLACEHOLDERS = {
    "user",
    "username",
    "name",
    "you",
    "me",
    "example",
    "runner",
    "node",
    "app",
    "ubuntu",
    "shared",
}


def personal_path(value: str) -> bool:
    match = _PERSONAL_PATH.match(value)
    return bool(match) and not re.search(r"[<>{}$%*]", value) and match[1].lower() not in _PLACEHOLDERS  # type: ignore[index]
