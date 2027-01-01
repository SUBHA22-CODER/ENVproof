"""Judgement tests. The sandbox outcome is supplied, so each rule is tested on its own."""

from __future__ import annotations

import pytest

from envproof.config import Config
from envproof.detector import Detector, error_lines
from envproof.engine import _static
from envproof.facts import CleanRoom, Event, Probe, Repair
from envproof.models import Code, Confidence, FixStatus, Phase, Severity
from envproof.units import Unit


def phase(name, output="", code=1):
    return Phase(
        unit="u", name=name, command="c", exit_code=code, duration_seconds=1, network=False, output_tail=output
    )


@pytest.fixture
def run(make):
    def _run(files, *, ecosystem="python", probe=None, config=None, prepare=None, **room):
        tree, config = make(files), config or Config()
        if prepare:
            prepare(tree)
        facts = _static(tree, Unit(ecosystem, "."), config)
        if probe is not None or room:
            probe = probe or {}
            facts.room = CleanRoom(
                installed=room.pop("installed", True),
                probe=Probe(
                    version="3.12",
                    installed=probe.get("installed", {}),
                    owners=probe.get("owners", {}),
                    resolves=probe.get("resolves", {}),
                ),
                **room,
            )
        return {f.key: f for f in Detector(tree, facts, config).detect()}

    return _run


def codes(findings):
    return {f.code for f in findings.values()} - {Code.RUNTIME_VERSION_UNDECLARED}


def test_missing_dependency_is_confirmed_by_the_clean_room(run):
    finding = run({"requirements.txt": "", "a.py": "import yaml\n"}, probe={})["missing-dependency:yaml"]
    assert (finding.severity, finding.confidence) == (Severity.ERROR, Confidence.CONFIRMED)
    assert finding.fix.snippet == "PyYAML"


def test_static_only_is_less_certain(run):
    finding = run({"requirements.txt": "", "a.py": "import yaml\n"})["missing-dependency:yaml"]
    assert finding.confidence is Confidence.LIKELY


def test_proven_fix_carries_the_version(run):
    repairs = {"yaml": Repair("PyYAML", "6.0.2", FixStatus.PROVEN)}
    finding = run({"requirements.txt": "", "a.py": "import yaml\n"}, repairs=repairs, tested=False, repaired_tests=True)
    fix = finding["missing-dependency:yaml"].fix
    assert (fix.snippet, fix.status) == ("PyYAML>=6.0.2", FixStatus.PROVEN)
    assert "tests-failed:tests" not in finding


def test_guessed_names_are_labelled(run):
    finding = run({"requirements.txt": "", "a.py": "import obscure_lib\n"}, probe={})
    assert "guess" in finding["missing-dependency:obscure_lib"].fix.summary


def test_transitive_dependency(run):
    probe = {"installed": {"urllib3": "2.1"}, "owners": {"urllib3": ["urllib3"]}, "resolves": {"urllib3": True}}
    found = run({"requirements.txt": "requests", "a.py": "import urllib3\n"}, probe=probe)
    assert found["transitive-dependency:urllib3"].severity is Severity.WARNING


@pytest.mark.parametrize(
    ("requirement", "module"),
    [
        ("PyYAML", "yaml"), ("opencv-python-headless", "cv2"), ("psycopg2", "psycopg2"), ("scikit-learn", "sklearn"),
        ("ruamel.yaml", "ruamel"),
    ],
)  # fmt: skip
def test_names_that_differ_from_the_import(run, requirement, module):
    probe = {"resolves": {module: True}, "owners": {module: [requirement]}}
    assert codes(run({"requirements.txt": requirement, "a.py": f"import {module}\n"}, probe=probe)) == set()


def test_first_party_modules_are_not_dependencies(run):
    files = {
        "pyproject.toml": "[project]\nname='x'\n",
        "src/shop/__init__.py": "",
        "src/shop/db.py": "",
        "src/shop/api.py": "import shop.db\nfrom .db import x\n",
        "tests/helpers.py": "",
        "tests/test_a.py": "import helpers\nimport shop\n",
    }
    assert codes(run(files, probe={})) == set()


def test_optional_and_guarded_imports_are_quiet(run):
    source = "try:\n    import ujson\nexcept ImportError:\n    ujson = None\n"
    assert codes(run({"requirements.txt": "", "a.py": source}, probe={})) == set()


def test_lazy_import_is_a_warning(run):
    found = run({"requirements.txt": "", "a.py": "def f():\n    import pandas\n"}, probe={})
    assert found["missing-dependency:pandas"].severity is Severity.WARNING


def test_dev_dependency_used_at_runtime(run):
    files = {"requirements.txt": "flask", "requirements-dev.txt": "rich", "a.py": "import rich\nimport flask\n"}
    probe = {"resolves": {"rich": True, "flask": True}}
    assert codes(run(files, probe=probe)) == {Code.DEV_DEPENDENCY_IN_RUNTIME}


def test_undeclared_test_runner_is_found_from_output(run):
    files = {"requirements.txt": "", "test_a.py": "def test_a():\n    pass\n"}
    output = "/envproof/venv/bin/python: No module named pytest"
    found = run(files, tested=False, phases=[phase("test", output)])
    assert found["missing-dependency:pytest"].severity is Severity.ERROR


def test_missing_manifest(run):
    found = run({"main.py": "import requests\nimport yaml\n"}, probe={})
    assert found["missing-manifest:."].fix.snippet == "requests\nPyYAML"


def test_file_on_this_machine_only(run, tmp_path, monkeypatch):
    from envproof.source import SourceTree

    monkeypatch.setattr(SourceTree, "exists_only_locally", lambda _, p: p == "settings_local.py")
    found = run({"requirements.txt": "", "a.py": "import settings_local\n"}, probe={})
    assert codes(found) == {Code.MISSING_FILE}
    assert found["missing-file:settings_local.py"].severity is Severity.ERROR


def test_environment_severities(run):
    source = 'import os\nA = os.environ["NEEDED"]\nB = os.getenv("MAYBE")\nC = os.environ["LISTED"]\n'
    files = {"requirements.txt": "", "a.py": source, ".env.example": "LISTED=\n"}
    found = run(files, tested=False, phases=[phase("test", "KeyError: 'NEEDED'")])
    assert found["undocumented-env-var:NEEDED"].severity is Severity.ERROR
    assert found["undocumented-env-var:MAYBE"].severity is Severity.INFO
    assert "undocumented-env-var:LISTED" not in found
    assert found["undocumented-env-var:NEEDED"].fix.file == ".env.example"


def test_missing_system_tool(run):
    files = {"requirements.txt": "psycopg2", "a.py": ""}
    failed = phase("install", "Error: pg_config executable not found.\nerror: command 'gcc' failed: No such file")
    found = run(files, installed=False, phases=[failed])
    assert found["missing-system-tool:gcc"].fix.snippet == 'system_packages = ["build-essential"]'
    assert "install-failed:install" in found


def test_observed_tool_is_a_warning_while_the_tests_are_unknown(run):
    events = [Event("exec", "git", "a.py", 3, False), Event("exec", "made-up", "a.py", 4, False)]
    found = run({"requirements.txt": "", "a.py": ""}, tested=None, test_events=events)
    assert found["missing-system-tool:git"].severity is Severity.WARNING
    assert "missing-system-tool:made-up" not in found


def test_network_attempts(run):
    events = [Event("network", "api.example.com", "test_a.py", 3, False)]
    files = {"requirements.txt": "", "a.py": ""}
    assert run(files, tested=True, test_events=events)["network-during-tests:api.example.com"].severity is Severity.INFO
    assert codes(run(files, tested=True, test_events=events, config=Config(test_network=True))) == set()


def test_unused_dependency_is_only_a_note(run):
    probe = {"owners": {"flask": ["flask"], "rich": ["rich"]}, "resolves": {"flask": True}}
    found = run({"requirements.txt": "flask\nrich", "a.py": "import flask\n"}, probe=probe, tested=True)
    assert found["unused-dependency:rich"].severity is Severity.INFO
    assert "unused-dependency:flask" not in found


def test_node_gaps(run):
    files = {
        "package.json": '{"dependencies":{"express":"4"},"private":true}',
        "src/a.ts": 'import express from "express";\nimport x from "left-pad/lib";\nimport fs from "fs";\n'
        'import { y } from "./b.js";\nimport z from "@/z";\nimport gone from "./gone";\n',
        "src/b.ts": "",
    }
    found = run(files, ecosystem="node", probe={"resolves": {"express": True}})
    assert codes(found) == {Code.MISSING_DEPENDENCY, Code.LOCKFILE_MISSING, Code.MISSING_FILE}
    assert found["missing-dependency:left-pad"].fix.snippet == "npm install left-pad"
    assert found["missing-file:src/gone"].severity is Severity.INFO


def test_node_aliases_and_workspace_packages(run):
    files = {
        "package.json": '{"name":"root"}',
        "tsconfig.json": '{"compilerOptions":{"paths":{"lib/*":["./src/lib/*"]}}}',
        "packages/ui/package.json": '{"name":"@acme/ui"}',
        "src/a.ts": 'import a from "lib/a";\nimport b from "@acme/ui/button";\nimport "virtual:x";\n',
    }
    assert codes(run(files, ecosystem="node", probe={})) == set()


def test_node_command_maps_to_its_package(run):
    files = {"package.json": '{"scripts":{"test":"vitest run"},"private":true}'}
    found = run(files, ecosystem="node", tested=False, phases=[phase("test", "sh: 1: vitest: not found")])
    assert "missing-dependency:vitest" in found


def test_committed_env_file_hides_its_values(run):
    found = run({"requirements.txt": "", "a.py": "", ".env": "KEY=hunter2secret\n"})
    assert "hunter2secret" not in found["env-file-committed:.env"].model_dump_json()


def test_error_lines():
    assert error_lines("noise\nE   ValueError: bad\nmore") == ["E   ValueError: bad"]
    assert error_lines("") == ["The command produced no output"]


def test_test_helpers_do_not_satisfy_shipped_code(run):
    files = {"requirements.txt": "", "app/main.py": "def f():\n    import redis\n", "tests/redis/helpers.py": ""}
    assert "missing-dependency:redis" in run(files, probe={}, tested=True)


def test_standalone_script_has_its_own_dependencies(run):
    """Found by running pytest-dev/pluggy."""
    script = "# /// script\n# dependencies = ['pydantic']\n# ///\nimport pydantic\n"
    assert not codes(run({"requirements.txt": "", "downstream/run.py": script}, probe={}, tested=True))


def test_optional_file_read_is_not_an_error(run, tmp_path):
    files = {"requirements.txt": "", "a.py": ""}
    events = [
        Event("missing_file", "local.cfg", "a.py", 1, False),
        Event("missing_file", ".git/HEAD", "a.py", 1, False),
    ]

    def local(tree):
        (tree.root / "local.cfg").write_text("")

    found = run(files, prepare=local, probe={}, tested=True, test_events=events)
    assert found["missing-file:local.cfg"].severity is Severity.INFO
    assert "missing-file:.git/HEAD" not in found


def test_missing_file_is_not_called_a_program(run):
    output = "FileNotFoundError: [Errno 2] No such file or directory: 'settings.json'"
    found = run({"requirements.txt": "", "a.py": ""}, tested=False, phases=[phase("test", output)])
    assert Code.MISSING_SYSTEM_TOOL not in codes(found)


def test_harmless_absent_program_is_a_note(run):
    events = [Event("exec", "git", "a.py", 1, False)]
    found = run({"requirements.txt": "", "a.py": ""}, tested=True, test_events=events)
    assert found["missing-system-tool:git"].severity is Severity.INFO


@pytest.mark.parametrize(
    ("output", "blocked"),
    [("socket.gaierror: [Errno -3] Temporary failure in name resolution", True), ("assert 1 == 2", False)],
)
def test_network_excuses_only_network_failures(make, output, blocked):
    tree = make({"requirements.txt": "", "a.py": ""})
    facts = _static(tree, Unit("python", "."), Config())
    events = [Event("network", "example.com", "a.py", 1, False)]
    facts.room = CleanRoom(installed=True, tested=False, phases=[phase("test", output)], test_events=events)
    assert bool(Detector(tree, facts, Config()).blocker()) is blocked


def test_unfetched_submodule_is_not_the_projects_fault(make):
    """Found by running python-poetry/tomlkit."""
    tree = make({"requirements.txt": "", "a.py": ""})
    tree.submodules = ["tests/data"]
    facts = _static(tree, Unit("python", "."), Config())
    output = "FileNotFoundError: [Errno 2] No such file or directory: '/envproof/work/tests/data/x'"
    events = [Event("missing_file", "tests/data/x", "a.py", 1, False)]
    facts.room = CleanRoom(installed=True, tested=False, phases=[phase("test", output)], test_events=events)
    detector = Detector(tree, facts, Config())
    assert "submodule" in detector.blocker()
    assert Code.MISSING_FILE not in {f.code for f in detector.detect()}


def test_backend_behind_an_extra(run):
    """Found by running agronholm/anyio: outcome comes with trio, which only the extra installs."""
    files = {
        "pyproject.toml": "[project]\nname='x'\ndependencies=['idna']\n[project.optional-dependencies]\ntrio=['trio']\n",
        "src/x/_trio.py": "import outcome\nimport trio\n",
    }
    assert "missing-dependency:outcome" not in run(files, probe={}, tested=True)


def test_pytest_plugin_may_import_pytest(run):
    files = {
        "pyproject.toml": "[project]\nname='x'\ndependencies=['idna']\n[project.entry-points]\npytest11={x='x.plugin'}\n"
        "[dependency-groups]\ntest=['pytest']\n",
        "src/x/plugin.py": "import pytest\n",
    }
    assert Code.DEV_DEPENDENCY_IN_RUNTIME not in codes(run(files, probe={"resolves": {"pytest": True}}, tested=True))


def test_interpreter_internals_are_not_packages(run):
    assert codes(run({"requirements.txt": "", "a.py": "import _interpreters\n"}, probe={})) == set()


@pytest.mark.parametrize("name", ["deno.json", "deno.jsonc", "deno.react-jsx.json"])
def test_deno_folder_is_another_environment(run, name):
    """Found by running axios/axios and honojs/hono."""
    files = {
        "package.json": '{"name": "x", "version": "1.0.0", "devDependencies": {"a": "1"}}',
        f"tests/deno/{name}": "{}",
        "tests/deno/a.test.ts": "import {x} from '@std/assert';\n",
    }
    assert Code.MISSING_DEPENDENCY not in codes(run(files, ecosystem="node", probe={}))


def test_missing_browsers_are_named(make):
    tree = make({"package.json": "{}"})
    facts = _static(tree, Unit("node", "."), Config())
    facts.room = CleanRoom(installed=True, tested=False, phases=[phase("test", "║     npx playwright install     ║")])
    assert "browsers" in Detector(tree, facts, Config()).blocker()


def test_flaky_tests_do_not_accuse(make):
    """Found by running jd/tenacity, which has a test that depends on timing."""
    tree = make({"requirements.txt": "", "a.py": ""})
    facts = _static(tree, Unit("python", "."), Config())
    facts.room = CleanRoom(installed=True, tested=False, flaky=True, phases=[phase("test", "assert 2 < 1.1")])
    assert "repeated" in Detector(tree, facts, Config()).blocker()


def test_failed_lookup_is_enough_to_blame_the_network(make):
    tree = make({"requirements.txt": "", "a.py": ""})
    facts = _static(tree, Unit("python", "."), Config())
    output = "socket.gaierror: [Errno -3] Temporary failure in name resolution"
    facts.room = CleanRoom(installed=True, tested=False, phases=[phase("test", output)])
    assert "network" in Detector(tree, facts, Config()).blocker()
