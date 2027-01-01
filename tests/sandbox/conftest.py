from __future__ import annotations

import pytest

from envproof.sandbox import docker


def pytest_collection_modifyitems(items):
    here = [i for i in items if "sandbox" in i.path.parts]
    for item in here:
        item.add_marker(pytest.mark.sandbox)
    if here and not docker.available():
        for item in here:
            item.add_marker(pytest.mark.skip(reason="Docker is not running"))
