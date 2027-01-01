from __future__ import annotations

import json

import pytest

from envproof.config import Config
from envproof.manifests import node as node_manifest
from envproof.manifests import python as python_manifest
from envproof.sandbox.plan import node_version, plan_node, plan_python, python_version
from envproof.units import Unit, discover


@pytest.mark.parametrize(
    ("constraint", "expected"),
    [
        (None, "3.12"), (">=3.9", "3.12"), ("<3.12", "3.11"), ("~=3.13", "3.13"), ("3.11.4", "3.11"), ("==3.10.*", "3.10"),
        (">=3.13,<3.14", "3.13"), (">=3.12.4", "3.12"),
    ],
)  # fmt: skip
def test_python_version(constraint, expected):
    assert python_version(constraint) == (expected, True)


def test_unavailable_python_is_admitted():
    assert python_version("==2.7.*") == ("3.12", False)
    assert python_version("nonsense!") == ("3.12", False)


@pytest.mark.parametrize(
    ("constraint", "expected"),
    [
        (None, 24), (">=18", 24), ("^22.1.0", 22), ("20.x", 20), (">=18 <23", 22), ("18 || 20", 20), ("v22.11.0", 22),
        ("lts/*", 24), ("20 - 22", 22), (">=20.0.0 <21.0.0", 20),
    ],
)  # fmt: skip
def test_node_version(constraint, expected):
    assert node_version(constraint) == (expected, True)


def python_plan(make, files, config=None):
    tree, unit = make(files), Unit("python", ".")
    return plan_python(tree, unit, python_manifest.read(tree, "."), config or Config())


def node_plan(make, files, config=None):
    tree, unit = make(files), Unit("node", ".")
    return plan_node(tree, unit, node_manifest.read(tree, "."), config or Config())


def test_requirements_install_order(make):
    plan = python_plan(
        make, {"requirements-dev.txt": "pytest", "requirements.txt": "x", "test_a.py": "def test_a(): 0"}
    )
    assert plan.install == ["pip install -r requirements.txt", "pip install -r requirements-dev.txt"]
    assert plan.test == "python -m pytest"


def test_extras_and_groups_are_distinguished(make):
    text = (
        "[project]\nname='a'\n[project.optional-dependencies]\ntest=['pytest']\naws=['boto3']\n"
        "[dependency-groups]\ndev=['ruff']\n"
    )
    plan = python_plan(make, {"pyproject.toml": text})
    assert plan.install[1:] == ["pip install -e '.[test]'", "pip install --group dev"]


def test_lockfile_installers(make):
    assert python_plan(make, {"pyproject.toml": "", "uv.lock": ""}).install[-1] == "uv sync --locked --all-groups"
    assert python_plan(make, {"poetry.lock": ""}).install[-1].startswith("poetry install")


def test_unittest_is_used_when_nothing_needs_pytest(make):
    source = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n"
    assert python_plan(make, {"requirements.txt": "", "test_a.py": source}).test == "python -m unittest discover"


def test_no_tests(make):
    assert python_plan(make, {"requirements.txt": "", "a.py": ""}).test is None


def test_shell_metacharacters_in_names_are_quoted(make):
    plan = python_plan(make, {"requirements/$(id) requirements.txt": "x", "requirements.txt": "y"})
    assert "pip install -r 'requirements/$(id) requirements.txt'" in plan.install


def test_node_managers(make):
    assert node_plan(make, {"package.json": "{}", "package-lock.json": "{}"}).install == ["npm ci"]
    assert node_plan(make, {"package.json": "{}"}).install == ["npm install"]


def test_pnpm_version_follows_the_lockfile(make):
    plan = node_plan(make, {"package.json": "{}", "pnpm-lock.yaml": "lockfileVersion: '6.0'\n"})
    assert "pnpm@8" in plan.install[0]
    assert plan.install[1] == "pnpm install --frozen-lockfile"


def test_modern_yarn(make):
    plan = node_plan(make, {"package.json": '{"packageManager":"yarn@4.1.0"}', "yarn.lock": "__metadata:\n"})
    assert "@yarnpkg/cli-dist@4.1.0" in plan.install[0]
    assert plan.install[1] == "yarn install --immutable"


def test_placeholder_test_script_is_no_test(make):
    scripts = {"test": 'echo "Error: no test specified" && exit 1', "build": "tsc"}
    plan = node_plan(make, {"package.json": json.dumps({"scripts": scripts})})
    assert plan.test is None
    assert plan.build == "npm run build"


def test_configuration_wins(make):
    config = Config(python="3.13", install=["make deps"], test="make check")
    plan = python_plan(make, {"requirements.txt": "x"}, config)
    assert (plan.image, plan.install, plan.test) == ("python:3.13-slim", ["make deps"], "make check")


def test_units(make):
    tree = make({"backend/requirements.txt": "", "frontend/package.json": "{}", "examples/x/package.json": "{}"})
    assert [u.id for u in discover(tree)[0]] == ["python:backend", "node:frontend"]


def test_workspace_root_covers_its_members(make):
    member = '{"scripts": {"test": "x"}}'
    tree = make({"package.json": '{"workspaces": ["packages/*"]}', "packages/a/package.json": member})
    assert [u.id for u in discover(tree)[0]] == ["node:."]
    tree = make({"pyproject.toml": "[tool.uv.workspace]\n", "plugins/a/pyproject.toml": ""})
    assert [u.id for u in discover(tree)[0]] == ["python:."]


def test_nested_projects_are_checked_or_reported(make):
    """A root package.json that only holds tooling must not hide the real project."""
    real = '{"scripts": {"test": "jest"}}'
    marker = '{"type": "module"}'
    tree = make(
        {"package.json": real, "web/package.json": real, "esm/package.json": marker, "a/b/c/package.json": real}
    )
    units, skipped = discover(tree)
    assert [u.id for u in units] == ["node:.", "node:web"]
    assert [u.id for u in skipped] == ["node:a/b/c"]


@pytest.mark.parametrize("script", ["echo ok", "true", "exit 0"])
def test_test_script_that_does_nothing_is_no_test(make, script):
    assert node_plan(make, {"package.json": json.dumps({"scripts": {"test": script}})}).test is None


def test_poetry_groups_need_poetry_even_without_a_lockfile(make):
    plan = python_plan(make, {"pyproject.toml": "[tool.poetry.group.dev.dependencies]\npytest = '*'\n"})
    assert plan.install[-1].startswith("poetry install")


def test_code_without_a_manifest_is_still_a_project(make):
    assert [u.id for u in discover(make({"main.py": "import x"}))[0]] == ["python:."]
    assert discover(make({"README.md": ""}))[0] == []
