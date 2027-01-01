from __future__ import annotations

import pytest

from envproof.config import load
from envproof.errors import ConfigError


def test_defaults(make):
    config = load(make({"a.py": ""}))
    assert not config.test_network
    assert config.install is None


def test_both_locations(make):
    assert load(make({"pyproject.toml": "[tool.envproof]\ntest = 'make test'\n"})).test == "make test"
    assert load(make({".envproof.toml": "test = 'tox'\n"})).test == "tox"


@pytest.mark.parametrize(
    "text",
    [
        "unknown = 1", "image = '--privileged'", "image = 'a b'", "python = '3.12; rm'", "env = {'A B' = 'x'}",
        "system_packages = ['git; curl evil']", "system_packages = ['-oDpkg::x']", "test_timeout = 999999", "broken = [",
    ],
)  # fmt: skip
def test_unsafe_or_invalid_settings_are_rejected(make, text):
    with pytest.raises(ConfigError):
        load(make({".envproof.toml": text}))
