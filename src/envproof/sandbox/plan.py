"""Decide how to install, build and test a unit using only what its repository declares."""

from __future__ import annotations

import ast
import re
import shlex
from dataclasses import dataclass, field

from packaging.specifiers import InvalidSpecifier, SpecifierSet

from envproof.config import Config
from envproof.manifests.base import Declared, join
from envproof.manifests.node import NodeDeclared
from envproof.manifests.python import TEST_GROUP, requirement_files
from envproof.sandbox.docker import ROOT, WORK
from envproof.source import SourceTree
from envproof.units import Unit

PYTHON_VERSIONS = ("3.12", "3.13", "3.14", "3.11", "3.10")  # in order of preference
NODE_VERSIONS = (24, 22, 26, 20)
VENV, TOOLS = f"{ROOT}/venv", f"{ROOT}/tools"


@dataclass
class Plan:
    image: str
    install: list[str]
    build: str | None
    test: str | None
    environment: dict[str, str] = field(default_factory=dict)
    prepare: str | None = None
    notes: list[str] = field(default_factory=list)


def _base_environment() -> dict[str, str]:
    return {
        "HOME": f"{ROOT}/home",
        "CI": "1",
        "LANG": "C.UTF-8",
        "ENVPROOF_WORK": WORK,
        "ENVPROOF_TRACE": f"{ROOT}/trace",
    }


# Python


def python_version(constraint: str | None) -> tuple[str, bool]:
    """Pick an interpreter. The flag is False when the constraint could not be honoured."""
    if not constraint:
        return PYTHON_VERSIONS[0], True
    exact = re.fullmatch(r"(?:cpython-?|==)?\s*(\d+\.\d+)(?:\.(?:\d+|\*))?", constraint.strip())
    if exact:
        return (exact[1], True) if exact[1] in PYTHON_VERSIONS else (PYTHON_VERSIONS[0], False)
    try:
        allowed = SpecifierSet(constraint)
    except InvalidSpecifier:
        return PYTHON_VERSIONS[0], False
    for version in PYTHON_VERSIONS:
        if allowed.contains(f"{version}.99") or allowed.contains(version):
            return version, True
    return PYTHON_VERSIONS[0], False


def plan_python(tree: SourceTree, unit: Unit, declared: Declared, config: Config) -> Plan:
    version, honoured = (config.python, True) if config.python else python_version(declared.runtime_constraint)
    plan = Plan(config.image or f"python:{version}-slim", [], config.build, None)
    if not honoured:
        plan.notes.append(f"No image matches Python constraint {declared.runtime_constraint!r}; used {version}.")
    plan.environment = _base_environment() | {
        "VIRTUAL_ENV": VENV,
        "PATH": f"{VENV}/bin:{TOOLS}/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin",
        "PYTHONPATH": f"{ROOT}/observer",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PIP_NO_INPUT": "1",
        "PIP_PROGRESS_BAR": "off",
        "UV_PROJECT_ENVIRONMENT": VENV,
        "UV_PYTHON_DOWNLOADS": "never",
        "UV_NO_PROGRESS": "1",
        "UV_LINK_MODE": "copy",
        "POETRY_NO_INTERACTION": "1",
        "POETRY_VIRTUALENVS_CREATE": "false",
    }
    plan.prepare = f"python -m venv {VENV}"
    if _uses_scm_version(tree, unit.directory):
        # A clean room has no git history, so tools that derive the version from tags need one.
        plan.environment["SETUPTOOLS_SCM_PRETEND_VERSION"] = "0.0.0"
        plan.environment["PDM_BUILD_SCM_VERSION"] = "0.0.0"
        plan.notes.append("The version comes from git tags, so a placeholder version was supplied.")
    plan.install = config.install if config.install is not None else _python_install(tree, unit, declared)
    plan.test = config.test or python_test_command(tree, unit, declared)
    return plan


def _uses_scm_version(tree: SourceTree, directory: str) -> bool:
    text = "".join(tree.read(join(directory, n)) or "" for n in ("pyproject.toml", "setup.py", "setup.cfg"))
    return any(word in text for word in ("setuptools_scm", "setuptools-scm", "hatch-vcs", "versioningit", "use_scm"))


def _python_install(tree: SourceTree, unit: Unit, declared: Declared) -> list[str]:
    locks = {p.rsplit("/", 1)[-1] for p in declared.lockfiles}
    pyproject = join(unit.directory, "pyproject.toml")
    if "uv.lock" in locks:
        flags = "".join(f" --extra {shlex.quote(g)}" for g in _test_extras(declared))
        return [
            f"python -m venv {TOOLS} && {TOOLS}/bin/pip install -q uv",
            f"uv sync --locked --all-groups{flags}",
        ]
    text = tree.read(pyproject) or ""
    if "poetry.lock" in locks or "[tool.poetry.group." in text or "[tool.poetry.dev-dependencies]" in text:
        return [f"python -m venv {TOOLS} && {TOOLS}/bin/pip install -q poetry", "poetry install --all-extras"]
    if "Pipfile.lock" in locks or any(p.endswith("Pipfile") for p in declared.manifests):
        action = "sync --dev" if "Pipfile.lock" in locks else "install --dev --skip-lock"
        return [f"python -m venv {TOOLS} && {TOOLS}/bin/pip install -q pipenv", f"pipenv {action}"]

    steps: list[str] = []
    prefix = "" if unit.directory in ("", ".") else unit.directory + "/"
    for path in requirement_files(tree, unit.directory):
        steps.append(f"pip install -r {shlex.quote(path.removeprefix(prefix))}")
    installable = (
        "[build-system]" in text
        or "[project]" in text
        or "[tool.poetry]" in text
        or any(tree.has(join(unit.directory, n)) for n in ("setup.py", "setup.cfg"))
    )
    if installable:
        extras = sorted(_test_extras(declared))
        steps.append("pip install -e " + shlex.quote("." + (f"[{','.join(extras)}]" if extras else "")))
    if declared.tool_requirements:
        steps.append("pip install " + " ".join(shlex.quote(r) for r in declared.tool_requirements))
    groups = sorted(g for g in declared.dependency_groups if TEST_GROUP.match(g))
    if groups:
        steps.insert(0, "python -m pip install -q --upgrade pip")  # --group needs pip 25.1
        steps += [f"pip install --group {shlex.quote(name)}" for name in groups]
    return steps


def _test_extras(declared: Declared) -> set[str]:
    names = {d.group for d in declared.dependencies if d.group and TEST_GROUP.match(d.group)}
    return names - declared.dependency_groups


def python_test_command(tree: SourceTree, unit: Unit, declared: Declared) -> str | None:
    tests = [
        p
        for p in tree.under(unit.directory)
        if re.search(r"(^|/)(test_[^/]*|[^/]*_test|tests)\.py$", p) and "/node_modules/" not in p
    ]
    if not tests:
        return None
    names = declared.names()
    if tree.has(join(unit.directory, "manage.py")) and "django" in names and "pytest-django" not in names:
        return "python manage.py test"
    configured = any(tree.has(join(unit.directory, n)) for n in ("pytest.ini", "conftest.py"))
    settings = "".join(tree.read(join(unit.directory, n)) or "" for n in ("pyproject.toml", "setup.cfg", "tox.ini"))
    if configured or "pytest" in declared.names() or "[tool.pytest" in settings or "[tool:pytest]" in settings:
        return "python -m pytest"
    return (
        "python -m pytest" if any(_needs_pytest(tree.read(p) or "") for p in tests) else "python -m unittest discover"
    )


def _needs_pytest(text: str) -> bool:
    try:
        module = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return False
    for node in module.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name.startswith("test"):
            return True
        if isinstance(node, ast.Import) and any(a.name == "pytest" for a in node.names):
            return True
    return False


# Node


def node_version(constraint: str | None) -> tuple[int, bool]:
    if not constraint or constraint.strip().lower() in ("*", "node", "stable", "lts/*", "latest"):
        return NODE_VERSIONS[0], True
    alternatives = [_node_range(part) for part in constraint.split("||")]
    for version in NODE_VERSIONS:
        if any(low <= version <= high for low, high in alternatives):
            return version, True
    return NODE_VERSIONS[0], False


def _node_range(text: str) -> tuple[int, int]:
    """Major-version bounds of one semver alternative. Enough to choose an image."""
    low, high = 0, 99
    if hyphen := re.fullmatch(r"\s*v?(\d+)\S*\s+-\s+v?(\d+)\S*\s*", text):
        return int(hyphen[1]), int(hyphen[2])
    for sign, major, rest in re.findall(r"(>=|<=|>|<|\^|~|=)?\s*v?(\d+)((?:\.[\dx*]+)*)", text):
        value = int(major)
        if sign in (">=", ">"):
            low = max(low, value)
        elif sign == "<=":
            high = min(high, value)
        elif sign == "<":
            high = min(high, value if re.search(r"[1-9]", rest) else value - 1)
        else:
            low, high = max(low, value), min(high, value)
    return low, high


def plan_node(tree: SourceTree, unit: Unit, declared: NodeDeclared, config: Config) -> Plan:
    if config.node:
        version, honoured = config.node, True
    else:
        major, honoured = node_version(declared.runtime_constraint)
        version = str(major)
    plan = Plan(config.image or f"node:{version}-slim", [], None, None)
    if not honoured:
        plan.notes.append(f"No image matches Node constraint {declared.runtime_constraint!r}; used {version}.")
    bins = f"{WORK}/node_modules/.bin:{TOOLS}/node_modules/.bin"
    plan.environment = _base_environment() | {
        "PATH": f"{bins}:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin",
        "NPM_CONFIG_UPDATE_NOTIFIER": "false",
        "NPM_CONFIG_FUND": "false",
        "NPM_CONFIG_AUDIT": "false",
        "NEXT_TELEMETRY_DISABLED": "1",
        "COREPACK_ENABLE_DOWNLOAD_PROMPT": "0",
        "YARN_NODE_LINKER": "node-modules",
        "YARN_ENABLE_TELEMETRY": "0",
    }
    plan.install = config.install if config.install is not None else _node_install(tree, unit, declared)
    runner = declared.package_manager
    plan.build = config.build or (f"{runner} run build" if "build" in declared.scripts else None)
    script = declared.scripts.get("test", "")
    if config.test:
        plan.test = config.test
    elif script and "no test specified" not in script and not _DOES_NOTHING.match(script):
        plan.test = f"{runner} run test"
    return plan


_DOES_NOTHING = re.compile(r"\s*(echo\b[^&|;]*|true|:|exit 0)\s*$")


def _node_install(tree: SourceTree, unit: Unit, declared: NodeDeclared) -> list[str]:
    manager, locked = declared.package_manager, bool(declared.lockfiles)
    if manager == "npm":
        return ["npm ci" if locked else "npm install"]
    package, version = manager, declared.manager_version
    lock = tree.read(declared.lockfiles[0]) or "" if locked else ""
    if manager == "pnpm" and version is None:
        found = re.search(r"lockfileVersion:\s*'?(\d+)", lock)
        version = {"5": "7", "6": "8"}.get(found[1], "10") if found else "10"
    if manager == "yarn":
        classic = "yarn lockfile v1" in lock or not lock
        version = version or ("1" if classic else "4")
        package = "yarn" if version.startswith("1") else "@yarnpkg/cli-dist"
    target = f"{package}@{version or 'latest'}"
    flag = ""
    if locked:
        flag = " --immutable" if package == "@yarnpkg/cli-dist" else " --frozen-lockfile"
    return [f"npm install --silent --prefix {TOOLS} {shlex.quote(target)}", f"{manager} install{flag}"]
