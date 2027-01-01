"""N9: static analysis of a 1,000-file repository in under 10 s.   python tests/performance/static_analysis.py"""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

from envproof.engine import verify

LIMIT = 10.0
MODULE = """import os
import json
import requests
from app.m{other} import thing_{other}

TOKEN = os.environ.get("TOKEN_{number}")


class Thing{number}:
    def run(self, value):
        return json.dumps({{"value": value, "n": {number}}})


def thing_{number}():
    return requests.get("https://example.com").status_code
"""


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for side in ("app", "web"):
            (root / side).mkdir()
        (root / "requirements.txt").write_text("requests\n")
        (root / "package.json").write_text('{"dependencies": {"react": "19"}}')
        for number in range(500):
            body = MODULE.format(number=number, other=(number + 1) % 500) + "\n\n# filler\n" * 40
            (root / "app" / f"m{number}.py").write_text(body)
            script = (
                f"import React from 'react';\nimport x from './m{(number + 1) % 500}';\n" + "export const a = 1;\n" * 60
            )
            (root / "web" / f"m{number}.ts").write_text(script)
        started = time.perf_counter()
        report = verify(root, clean_room=False)
        elapsed = time.perf_counter() - started
    print(f"1,002 files in {elapsed:.2f} s (limit {LIMIT:.0f} s), {len(report.findings)} findings")
    raise SystemExit(elapsed > LIMIT)


if __name__ == "__main__":
    main()
