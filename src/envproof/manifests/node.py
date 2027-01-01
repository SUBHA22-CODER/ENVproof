"""Read package.json and Node lockfiles."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from envproof.manifests.base import Declared, Dependency, Scope, join
from envproof.source import SourceTree

LOCKFILES = {
    "package-lock.json": "npm",
    "npm-shrinkwrap.json": "npm",
    "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "yarn",
    "bun.lock": "bun",
    "bun.lockb": "bun",
}
SECTIONS = {
    "dependencies": Scope.RUNTIME,
    "devDependencies": Scope.DEV,
    "peerDependencies": Scope.RUNTIME,
    "optionalDependencies": Scope.OPTIONAL,
}


@dataclass
class NodeDeclared(Declared):
    scripts: dict[str, str] = field(default_factory=dict)
    package_manager: str = "npm"
    manager_version: str | None = None
    library: bool = False
    workspaces: bool = False
    lock_mismatch: list[str] = field(default_factory=list)


def read(tree: SourceTree, directory: str) -> NodeDeclared:
    declared = NodeDeclared()
    path = join(directory, "package.json")
    text = tree.read(path)
    if text is None:
        return declared
    declared.manifests.append(path)
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as error:
        declared.problems.append(f"{path} is not valid JSON: {error}")
        return declared
    if not isinstance(data, dict):
        declared.problems.append(f"{path} is not a JSON object")
        return declared
    for section, scope in SECTIONS.items():
        for name, version in _table(data.get(section)).items():
            declared.dependencies.append(Dependency(name, scope, path, str(version), section))
    project = data.get("name")
    declared.project_name = project if isinstance(project, str) else None
    declared.scripts = {k: v for k, v in _table(data.get("scripts")).items() if isinstance(v, str)}
    declared.workspaces = bool(data.get("workspaces")) or tree.has(join(directory, "pnpm-workspace.yaml"))
    declared.library = not data.get("private") and isinstance(data.get("version"), str)
    engines = _table(data.get("engines")).get("node")
    if isinstance(engines, str):
        declared.runtime_constraint, declared.runtime_source = engines, path
    for name in (".nvmrc", ".node-version"):
        version = (tree.read(join(directory, name)) or "").strip()
        if version and declared.runtime_constraint is None:
            declared.runtime_constraint, declared.runtime_source = version, name
    for lock, manager in LOCKFILES.items():
        if tree.has(join(directory, lock)):
            if not declared.lockfiles:
                declared.package_manager = manager
            declared.lockfiles.append(join(directory, lock))
    _manager(data.get("packageManager"), declared)
    _npm_lock(tree, directory, data, declared)
    return declared


def _table(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _manager(value: Any, declared: NodeDeclared) -> None:
    match = re.match(r"(npm|pnpm|yarn|bun)@(\d+\.\d+\.\d+)", value) if isinstance(value, str) else None
    if match:
        declared.package_manager, declared.manager_version = match[1], match[2]


def _npm_lock(tree: SourceTree, directory: str, package: dict[str, Any], declared: NodeDeclared) -> None:
    """Compare package.json with the copy of it that npm stores in the lockfile."""
    text = tree.read(join(directory, "package-lock.json"))
    if text is None:
        return
    try:
        root = _table(_table(json.loads(text).get("packages")).get(""))
    except (json.JSONDecodeError, AttributeError, RecursionError):
        declared.problems.append("package-lock.json is not valid JSON")
        return
    if not root:
        return
    for section in ("dependencies", "devDependencies", "optionalDependencies"):
        wanted, locked = _table(package.get(section)), _table(root.get(section))
        declared.lock_mismatch += [n for n, v in wanted.items() if locked.get(n) != v]
        declared.lock_mismatch += [n for n in locked if n not in wanted]
