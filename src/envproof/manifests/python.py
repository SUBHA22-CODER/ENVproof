"""Read Python declarations without executing anything."""

from __future__ import annotations

import ast
import configparser
import re
import tomllib
from pathlib import PurePosixPath
from typing import Any

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

from envproof.manifests.base import Declared, Dependency, Scope, join
from envproof.source import SourceTree

LOCKFILES = ("uv.lock", "poetry.lock", "pdm.lock", "Pipfile.lock", "pylock.toml")
DEV_WORDS = re.compile(r"(^|[-_./])(dev|develop|development|test|tests|testing|lint|ci|typing|docs?)([-_./]|$)", re.I)
TEST_GROUP = re.compile(r"^(dev|develop|development|test|tests|testing)$", re.I)


def requirement_files(tree: SourceTree, directory: str) -> list[str]:
    """requirements*.txt in the project directory and in requirements/."""
    found = []
    for path in tree.under(directory):
        relative = PurePosixPath(path)
        if directory not in ("", "."):
            relative = relative.relative_to(directory)
        name = relative.name.lower()
        if relative.suffix != ".txt":
            continue
        top = len(relative.parts) == 1 and "requirements" in name
        nested = len(relative.parts) == 2 and relative.parts[0].lower() == "requirements"
        if top or nested:
            found.append(path)
    return sorted(found, key=lambda p: (_is_dev_file(p), p))


def _is_dev_file(path: str) -> bool:
    return bool(DEV_WORDS.search(PurePosixPath(path).stem))


def read(tree: SourceTree, directory: str) -> Declared:
    declared = Declared()
    declared.lockfiles = [p for n in LOCKFILES if tree.has(p := join(directory, n))]
    _pyproject(tree, directory, declared)
    _setup_cfg(tree, directory, declared)
    _setup_py(tree, directory, declared)
    _pipfile(tree, directory, declared)
    _tox(tree, directory, declared)
    for path in requirement_files(tree, directory):
        declared.manifests.append(path)
        scope = Scope.DEV if _is_dev_file(path) else Scope.RUNTIME
        _requirements(tree, path, scope, declared, set())
    if declared.runtime_constraint is None:
        version = (tree.read(join(directory, ".python-version")) or "").strip().splitlines()
        if version:
            declared.runtime_constraint, declared.runtime_source = version[0].strip(), ".python-version"
    return declared


def _add(declared: Declared, text: str, scope: Scope, file: str, group: str | None = None) -> None:
    try:
        requirement = Requirement(text)
    except InvalidRequirement:
        declared.problems.append(f"{file}: cannot parse requirement {text!r}")
        return
    name = str(canonicalize_name(requirement.name))
    declared.dependencies.append(Dependency(name, scope, file, str(requirement.specifier), group))


def _strings(value: Any) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _table(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _group_scope(name: str) -> Scope:
    return Scope.DEV if DEV_WORDS.search(name) else Scope.OPTIONAL


def _pyproject(tree: SourceTree, directory: str, declared: Declared) -> None:
    path = join(directory, "pyproject.toml")
    text = tree.read(path)
    if text is None:
        return
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        declared.problems.append(f"{path} is not valid TOML: {error}")
        return
    project, tool = _table(data.get("project")), _table(data.get("tool"))
    poetry = _table(tool.get("poetry"))
    if project or poetry or "build-system" in data or "dependency-groups" in data:
        declared.manifests.append(path)
    name = project.get("name") or poetry.get("name")
    declared.project_name = str(canonicalize_name(name)) if isinstance(name, str) else None
    for item in _strings(project.get("dependencies")):
        _add(declared, item, Scope.RUNTIME, path)
    for group, items in _table(project.get("optional-dependencies")).items():
        for item in _strings(items):
            _add(declared, item, _group_scope(group), path, group)
    declared.dependency_groups = set(_table(data.get("dependency-groups")))
    for group, items in _table(data.get("dependency-groups")).items():
        for item in _strings(items):  # include-group tables refer to groups read here anyway
            _add(declared, item, Scope.DEV, path, group)
    for name, environment in _table(_table(tool.get("hatch")).get("envs")).items():
        if name in ("default", "test", "tests", "dev", "hatch-test"):
            for key in ("dependencies", "extra-dependencies"):
                for item in _strings(_table(environment).get(key)):
                    _tool_requirement(declared, item, path)
    constraint = project.get("requires-python")
    _poetry(poetry, path, declared)
    if isinstance(constraint, str):
        declared.runtime_constraint, declared.runtime_source = constraint, path


def _poetry(poetry: dict[str, Any], path: str, declared: Declared) -> None:
    def add(table: Any, scope: Scope, group: str | None) -> None:
        for name, value in _table(table).items():
            if name.lower() == "python":
                version = value if isinstance(value, str) else None
                if version and declared.runtime_constraint is None:
                    declared.runtime_constraint = _poetry_constraint(version)
                    declared.runtime_source = path
                continue
            optional = isinstance(value, dict) and value.get("optional") is True
            used = Scope.OPTIONAL if optional else scope
            declared.dependencies.append(Dependency(str(canonicalize_name(name)), used, path, "", group))

    add(poetry.get("dependencies"), Scope.RUNTIME, None)
    add(poetry.get("dev-dependencies"), Scope.DEV, "dev")
    for group, table in _table(poetry.get("group")).items():
        add(_table(table).get("dependencies"), Scope.DEV, group)


def _poetry_constraint(text: str) -> str:
    """Translate Poetry's caret and tilde forms into a PEP 440 range."""
    match = re.fullmatch(r"([\^~])\s*(\d+)(?:\.(\d+))?(?:\.\d+)*", text.strip())
    if not match:
        return text
    sign, major, minor = match[1], int(match[2]), int(match[3] or 0)
    upper = f"{major}.{minor + 1}" if sign == "~" and match[3] else f"{major + 1}"
    return f">={major}.{minor},<{upper}"


def _setup_cfg(tree: SourceTree, directory: str, declared: Declared) -> None:
    path = join(directory, "setup.cfg")
    text = tree.read(path)
    if text is None:
        return
    parser = configparser.RawConfigParser()
    try:
        parser.read_string(text)
    except configparser.Error:
        declared.problems.append(f"{path} cannot be parsed")
        return
    if not parser.has_section("metadata") and not parser.has_section("options"):
        return
    declared.manifests.append(path)
    if declared.project_name is None and parser.has_option("metadata", "name"):
        declared.project_name = str(canonicalize_name(parser.get("metadata", "name")))
    if declared.runtime_constraint is None and parser.has_option("options", "python_requires"):
        declared.runtime_constraint = parser.get("options", "python_requires")
        declared.runtime_source = path

    def lines(section: str, option: str) -> list[str]:
        raw = parser.get(section, option) if parser.has_option(section, option) else ""
        return [line.split(" #")[0].strip() for line in raw.splitlines() if line.strip() and line.strip()[0] != "#"]

    for item in lines("options", "install_requires"):
        _add(declared, item, Scope.RUNTIME, path)
    if parser.has_section("options.extras_require"):
        for group in parser.options("options.extras_require"):
            for item in lines("options.extras_require", group):
                _add(declared, item, _group_scope(group), path, group)


def _setup_py(tree: SourceTree, directory: str, declared: Declared) -> None:
    path = join(directory, "setup.py")
    text = tree.read(path)
    if text is None:
        return
    declared.manifests.append(path)
    try:
        module = ast.parse(text)
    except (SyntaxError, ValueError):
        declared.problems.append(f"{path} cannot be parsed")
        return
    constants: dict[str, Any] = {}
    for node in module.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            constants[node.targets[0].id] = _literal(node.value, constants)
    for call in ast.walk(module):
        if not (isinstance(call, ast.Call) and _call_name(call) == "setup"):
            continue
        arguments = {k.arg: _literal(k.value, constants) for k in call.keywords if k.arg}
        if declared.project_name is None and isinstance(arguments.get("name"), str):
            declared.project_name = str(canonicalize_name(arguments["name"]))
        if declared.runtime_constraint is None and isinstance(arguments.get("python_requires"), str):
            declared.runtime_constraint, declared.runtime_source = arguments["python_requires"], path
        if "install_requires" in arguments and arguments["install_requires"] is None:
            declared.problems.append(f"{path}: install_requires is computed, so it was not read")
        for item in _strings(arguments.get("install_requires")):
            _add(declared, item, Scope.RUNTIME, path)
        for group, items in _table(arguments.get("extras_require")).items():
            for item in _strings(items):
                _add(declared, item, _group_scope(str(group)), path, str(group))


def _call_name(node: ast.Call) -> str:
    return node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")


def _literal(node: ast.expr, constants: dict[str, Any]) -> Any:
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, RecursionError):
        return None


def _tool_requirement(declared: Declared, text: str, file: str) -> None:
    before = len(declared.dependencies)
    _add(declared, text, Scope.DEV, file)
    if len(declared.dependencies) > before:
        declared.tool_requirements.append(text)


def _tox(tree: SourceTree, directory: str, declared: Declared) -> None:
    path = join(directory, "tox.ini")
    text = tree.read(path)
    if text is None:
        return
    parser = configparser.RawConfigParser(strict=False)
    try:
        parser.read_string(text)
        raw = parser.get("testenv", "deps", fallback="")
    except configparser.Error:
        return
    for line in (item.strip() for item in raw.splitlines()):
        # Lines with substitutions, factors or file references need tox itself to interpret.
        if line and not re.search(r"^[-#.]|[{}]|^[\w,.!-]+:\s", line):
            _tool_requirement(declared, line, path)


def _pipfile(tree: SourceTree, directory: str, declared: Declared) -> None:
    path = join(directory, "Pipfile")
    text = tree.read(path)
    if text is None:
        return
    declared.manifests.append(path)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        declared.problems.append(f"{path} is not valid TOML")
        return
    for section, scope in (("packages", Scope.RUNTIME), ("dev-packages", Scope.DEV)):
        for name in _table(data.get(section)):
            declared.dependencies.append(Dependency(str(canonicalize_name(name)), scope, path))
    version = _table(data.get("requires")).get("python_version")
    if isinstance(version, str) and declared.runtime_constraint is None:
        declared.runtime_constraint, declared.runtime_source = f"=={version}.*", path


def _requirements(tree: SourceTree, path: str, scope: Scope, declared: Declared, seen: set[str]) -> None:
    if path in seen:
        return
    seen.add(path)
    text = tree.read(path)
    if text is None:
        declared.problems.append(f"{path} is referenced but missing")
        return
    for raw in text.replace("\\\n", " ").splitlines():
        line = re.sub(r"(^|\s)#.*$", "", raw).strip()
        if not line:
            continue
        include = re.match(r"(?:-r|--requirement)[\s=]+(\S+)", line)
        if include:
            base = PurePosixPath(path).parent
            _requirements(tree, _resolve(base, include[1]), scope, declared, seen)
            continue
        if egg := re.search(r"#egg=([A-Za-z0-9._-]+)", raw):
            declared.dependencies.append(Dependency(str(canonicalize_name(egg[1])), scope, path))
            continue
        if line.startswith(("-", ".", "/")) or re.match(r"(git\+|https?:)", line):
            continue
        _add(declared, re.split(r"\s--(?:hash|config-settings|global-option)", line)[0].strip(), scope, path)


def _resolve(base: PurePosixPath, relative: str) -> str:
    parts: list[str] = list(base.parts)
    for part in PurePosixPath(relative).parts:
        if part == "..":
            if parts:
                parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)
