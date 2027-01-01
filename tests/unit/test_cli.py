from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from envproof import cli, engine
from envproof.errors import ConfigError, SandboxError

runner = CliRunner()


def test_static_check_never_verifies(write, tmp_path):
    root = write({"requirements.txt": "requests", "a.py": "import requests\n"})
    target = tmp_path / "r.json"
    result = runner.invoke(cli.app, ["check", str(root), "--static", "-q", "-o", str(target)])
    assert result.exit_code == 2
    assert json.loads(target.read_text("utf-8"))["verdict"] == "inconclusive"


def test_gap_fails(write):
    root = write({"requirements.txt": "", "a.py": "import requests\n"})
    result = runner.invoke(cli.app, ["check", str(root), "--static", "-q", "-f", "markdown"])
    assert result.exit_code == 1
    assert "requests" in result.output


@pytest.mark.parametrize("error", [ConfigError("bad"), SandboxError("no docker")])
def test_tool_problems_have_their_own_exit_code(monkeypatch, tmp_path, error):
    def fail(*_, **__):
        raise error

    monkeypatch.setattr(cli, "verify", fail)
    assert runner.invoke(cli.app, ["check", str(tmp_path)]).exit_code == 3


def test_output_suffix_is_checked_before_running(tmp_path):
    assert runner.invoke(cli.app, ["check", str(tmp_path), "-o", "x.pdf"]).exit_code == 2


def test_image_allow_list(write):
    root = write({".envproof.toml": "image = 'evil/image'", "requirements.txt": ""})
    with pytest.raises(ConfigError, match="not allowed"):
        engine.verify(root, clean_room=False, allowed_images=frozenset())


def test_suppression(write):
    config = "ignore = ['missing-dependency:requests']"
    root = write({".envproof.toml": config, "requirements.txt": "", "a.py": "import requests\n"})
    report = engine.verify(root, clean_room=False)
    assert report.active() == [f for f in report.findings if f.code.value != "missing-dependency"]
    assert any(f.suppressed for f in report.findings)
