from __future__ import annotations

from collections.abc import Callable
from itertools import count
from pathlib import Path

import pytest

from envproof.source import SourceTree, snapshot

Make = Callable[[dict[str, str]], SourceTree]


@pytest.fixture
def write(tmp_path: Path) -> Callable[[dict[str, str]], Path]:
    number = count()

    def _write(files: dict[str, str]) -> Path:
        root = tmp_path / f"repo{next(number)}"
        root.mkdir()
        for name, content in files.items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="\n")
        return root

    return _write


@pytest.fixture
def make(write: Callable[[dict[str, str]], Path]) -> Make:
    return lambda files: snapshot(write(files))
