from __future__ import annotations

from envproof.analysis import environment, node, python


def test_python_reads(make):
    source = """
import os
from os import environ, getenv
a = os.environ["REQUIRED"]
b = os.environ.get("WITH_DEFAULT", "x")
c = os.getenv("OPTIONAL")
d = environ["ALSO"]
e = getenv("SHORT")
os.environ["WRITTEN"] = "1"
del os.environ["DELETED"]
"""
    found = {u.name: u.required for u in python.analyse(make({"a.py": source}), ".").env}
    assert found == {"REQUIRED": True, "WITH_DEFAULT": False, "OPTIONAL": False, "ALSO": True, "SHORT": False}


def test_pydantic_settings(make):
    source = """
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_")
    database_url: str
    debug: bool = False
    _private: int
"""
    assert [u.name for u in python.analyse(make({"a.py": source}), ".").env] == ["APP_DATABASE_URL"]


def test_node_reads(make):
    source = """
const a = process.env.PLAIN;
const b = process.env.FALLBACK || "x";
const c = process.env["BRACKET"] ?? "y";
if (!process.env.TESTED) {}
process.env.WRITTEN = "1";
const d = import.meta.env.VITE_URL;
// process.env.COMMENT
const s = "process.env.STRING";
const t = `${process.env.TEMPLATE}/x`;
"""
    found = {u.name: u.required for u in node.analyse(make({"a.ts": source}), ".").env}
    assert found == {
        "PLAIN": True,
        "FALLBACK": False,
        "BRACKET": False,
        "TESTED": False,
        "VITE_URL": True,
        "TEMPLATE": True,
    }


def test_documented_names(make):
    tree = make(
        {
            ".env.example": "API_KEY=\n",
            "README.md": "Set `DATABASE_URL` first.",
            ".github/workflows/ci.yml": "env:\n  CI_TOKEN: x\n",
            "app.py": "NOT_DOCS = 1",
        }
    )
    known = environment.documented(tree)
    assert {"API_KEY", "DATABASE_URL", "CI_TOKEN"} <= set(known)
    assert "NOT_DOCS" not in known
    assert environment.template_file(tree) == ".env.example"


def test_committed_env_files(make):
    tree = make({".env": "KEY=value\n", "web/.env.local": "EMPTY=\n", ".env.example": "KEY=x\n"})
    assert environment.committed_env_files(tree) == [".env"]


def test_standard_names_need_no_documentation():
    assert environment.is_standard("GITHUB_SHA")
    assert environment.is_standard("PATH")
    assert not environment.is_standard("DATABASE_URL")
