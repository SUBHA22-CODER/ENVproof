"""Whole checks against real containers and real package registries."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from envproof.engine import verify
from envproof.models import FixStatus, Severity, Verdict

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def check(tmp_path):
    def _check(name):
        # Copied out of this repository, so git does not describe the fixture.
        target = tmp_path / name
        shutil.copytree(FIXTURES / name, target)
        return verify(target)

    return _check


def by_key(report):
    return {f.key: f for f in report.findings}


@pytest.mark.parametrize("name", ["py_ok", "node_ok"])
def test_healthy_projects_are_verified(check, name):
    report = check(name)
    assert (report.verdict, report.score) == (Verdict.VERIFIED, 100), report.model_dump_json(indent=1)
    test = next(p for p in report.phases if p.name == "test")
    assert test.exit_code == 0
    assert not test.network
    assert report.units[0].image_digest


def test_python_gaps(check):
    report = check("py_gaps")
    found = by_key(report)
    assert report.verdict is Verdict.FAILED
    yaml = found["missing-dependency:yaml"]
    assert yaml.fix.status is FixStatus.PROVEN
    assert yaml.fix.snippet.startswith("PyYAML>=")
    assert found["transitive-dependency:urllib3"].severity is Severity.WARNING
    assert found["missing-system-tool:git"].fix.snippet == 'system_packages = ["git"]'
    assert "undocumented-env-var:SERVICE_TOKEN" in found
    assert any(k.startswith("machine-specific-path:service.py") for k in found)


def test_node_gaps(check):
    report = check("node_gaps")
    found = by_key(report)
    assert report.verdict is Verdict.FAILED
    assert found["missing-dependency:slugify"].fix.status is FixStatus.PROVEN
    assert "transitive-dependency:ms" in found
    assert "undocumented-env-var:API_KEY" in found


def test_file_left_out_by_gitignore(write):
    root = write(
        {
            ".gitignore": "data.json\n",
            "data.json": "{}",
            "requirements.txt": "pytest==8.3.4\n",
            "test_a.py": "import json\n\n\ndef test_a():\n    assert json.load(open('data.json')) == {}\n",
        }
    )
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True, capture_output=True)
    report = verify(root)
    assert report.verdict is Verdict.FAILED
    assert by_key(report)["missing-file:data.json"].severity is Severity.ERROR


def test_network_need_is_inconclusive_not_failed(write):
    source = (
        "import unittest, urllib.request\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n"
        "        urllib.request.urlopen('https://example.com', timeout=5)\n"
    )
    report = verify(write({"requirements.txt": "", "test_a.py": source}))
    assert report.verdict is Verdict.INCONCLUSIVE
    assert "network-during-tests:example.com" in by_key(report)


def test_timeout_is_inconclusive(write):
    files = {
        ".envproof.toml": 'test_timeout = 10\ntest = "sleep 60"\n',
        "requirements.txt": "",
        "test_a.py": "",
    }
    report = verify(write(files))
    assert report.verdict is Verdict.INCONCLUSIVE
    assert report.phases[-1].timed_out


def test_broken_install(write):
    report = verify(write({"requirements.txt": "envproof-no-such-package-1==9.9\n", "a.py": ""}))
    assert report.verdict is Verdict.FAILED
    assert "install-failed:install" in by_key(report)
    assert next(c for c in report.checks if c.id == "tests").status.value == "not_verified"


def test_declared_system_package_is_installed(write):
    files = {
        ".envproof.toml": 'system_packages = ["jq"]\ntest = "jq --version"\n',
        "requirements.txt": "",
        "test_a.py": "",
    }
    assert verify(write(files)).verdict is Verdict.VERIFIED


def test_es_modules_are_observed(write):
    files = {
        "package.json": '{"type":"module","private":true,"scripts":{"test":"node --test"}}',
        "a.test.js": 'import test from "node:test";\nimport { execSync } from "node:child_process";\n'
        'test("x", () => { try { execSync("ffmpeg -version", { stdio: "ignore" }); } catch {} });\n',
    }
    report = verify(write(files))
    assert report.verdict is Verdict.VERIFIED
    assert "missing-system-tool:ffmpeg" in by_key(report)


def test_flaky_tests_are_inconclusive(tmp_path):
    (tmp_path / "requirements.txt").write_text("pytest\n")
    (tmp_path / "test_x.py").write_text(
        "import tempfile\nfrom pathlib import Path\n\n\ndef test_x():\n    assert tempfile.gettempdir() == '/ram'\n    mark = Path('/tmp/seen')\n    seen = mark.exists()\n"
        "    mark.touch()\n    assert seen\n"
    )
    report = verify(tmp_path)
    assert report.verdict is Verdict.INCONCLUSIVE
    assert "repeated" in report.verdict_reason
    assert [p.name for p in report.phases][-2:] == ["test", "test again"]
