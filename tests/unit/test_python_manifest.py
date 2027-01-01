from __future__ import annotations

from envproof.manifests import Scope, python


def scopes(declared):
    return {d.name: d.scope for d in declared.dependencies}


def test_pep621_extras_and_groups(make):
    declared = python.read(
        make(
            {
                "pyproject.toml": """
[project]
name = "My.App"
requires-python = ">=3.11"
dependencies = ["Requests>=2", "uvicorn[standard]"]
[project.optional-dependencies]
test = ["pytest"]
redis = ["redis"]
[dependency-groups]
dev = ["ruff", {include-group = "lint"}]
lint = ["mypy"]
"""
            }
        ),
        ".",
    )
    assert declared.project_name == "my-app"
    assert declared.runtime_constraint == ">=3.11"
    assert scopes(declared) == {
        "requests": Scope.RUNTIME,
        "uvicorn": Scope.RUNTIME,
        "pytest": Scope.DEV,
        "redis": Scope.OPTIONAL,
        "ruff": Scope.DEV,
        "mypy": Scope.DEV,
    }
    assert declared.dependency_groups == {"dev", "lint"}


def test_poetry(make):
    text = """
[tool.poetry]
name = "shop"
[tool.poetry.dependencies]
python = "^3.10"
httpx = "^0.27"
redis = {version = "*", optional = true}
[tool.poetry.group.dev.dependencies]
pytest = "*"
"""
    declared = python.read(make({"pyproject.toml": text}), ".")
    assert declared.runtime_constraint == ">=3.10,<4"
    assert scopes(declared) == {"httpx": Scope.RUNTIME, "redis": Scope.OPTIONAL, "pytest": Scope.DEV}


def test_requirements_with_includes_hashes_and_comments(make):
    tree = make(
        {
            "requirements.txt": "-r requirements/base.txt\n# note\nflask==3.0  # web\n-e .\n"
            "git+https://github.com/x/y#egg=y-lib\nnumpy==1.0 \\\n    --hash=sha256:abc\n",
            "requirements/base.txt": "attrs\n-r ../requirements.txt\n",
            "requirements-dev.txt": "pytest\n",
        }
    )
    declared = python.read(tree, ".")
    assert {"flask", "y-lib", "numpy", "attrs"} <= declared.names(Scope.RUNTIME)
    assert declared.names(Scope.DEV) == {"pytest"}
    assert declared.problems == []


def test_setup_cfg_and_setup_py(make):
    tree = make(
        {
            "setup.cfg": "[metadata]\nname = old\n[options]\npython_requires = >=3.9\ninstall_requires =\n    six\n",
            "setup.py": "from setuptools import setup\nREQ = ['click']\n"
            "setup(install_requires=REQ, extras_require={'test': ['nose']})\n",
        }
    )
    declared = python.read(tree, ".")
    assert declared.project_name == "old"
    assert scopes(declared) == {"six": Scope.RUNTIME, "click": Scope.RUNTIME, "nose": Scope.DEV}


def test_setup_py_is_never_executed(make, tmp_path):
    flag = tmp_path / "ran"
    tree = make({"setup.py": f"open({str(flag)!r}, 'w')\nfrom setuptools import setup\nsetup(install_requires=f())\n"})
    declared = python.read(tree, ".")
    assert not flag.exists()
    assert any("computed" in p for p in declared.problems)


def test_tox_and_hatch_environments(make):
    tree = make(
        {
            "tox.ini": "[testenv]\ndeps =\n    pytest\n    py39: mock\n    -r x.txt\n    {env:Y}\n",
            "pyproject.toml": "[project]\nname='a'\n[tool.hatch.envs.test]\ndependencies=['responses']\n",
        }
    )
    declared = python.read(tree, ".")
    assert sorted(declared.tool_requirements) == ["pytest", "responses"]


def test_broken_files_are_reported_not_raised(make):
    tree = make({"pyproject.toml": "[project", "setup.py": "def (", "requirements.txt": "???\n-r gone.txt\n"})
    assert len(python.read(tree, ".").problems) == 4


def test_python_version_file(make):
    declared = python.read(make({".python-version": "3.11.4\n", "requirements.txt": ""}), ".")
    assert declared.runtime_constraint == "3.11.4"
