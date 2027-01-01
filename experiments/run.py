"""Check each selected commit in a clean room and store the reports.

    python experiments/run.py experiments/changes.json OUTPUT_FOLDER [--jobs 3]

Runs the code of the listed repositories inside sandboxes. Finished commits are skipped, so it can be resumed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from envproof.engine import verify
from envproof.errors import EnvproofError
from envproof.sandbox.docker import Limits


def check(change: dict[str, str], output: Path) -> None:
    name = f"{change['repository'].replace('/', '__')}@{change['sha'][:10]}"
    target = output / f"{name}.json"
    if target.exists():
        return
    with tempfile.TemporaryDirectory(prefix="envproof-exp-", ignore_cleanup_errors=True) as folder:
        url = f"https://github.com/{change['repository']}.git"
        for args in (
            ["init", "-q"],
            ["-c", "core.longpaths=true", "fetch", "-q", "--depth", "1", "--no-tags", url, change["sha"]],
            ["-c", "core.longpaths=true", "-c", "core.autocrlf=false", "checkout", "-q", "--detach", "FETCH_HEAD"],
        ):
            subprocess.run(["git", "-C", folder, *args], check=True, capture_output=True, timeout=180)
        try:
            report = verify(Path(folder), project=change["repository"], limits=Limits(memory="2g", cpus="3"))
        except EnvproofError as error:
            print(f"{name}: {error}", flush=True)
            return
    target.write_text(report.model_dump_json(indent=1), "utf-8")
    seconds = round(report.duration_seconds)
    print(f"{name}: {report.verdict} {report.score} {seconds} s {report.verdict_reason}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("changes", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=3)
    options = parser.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    changes = json.loads(options.changes.read_text("utf-8"))
    with ThreadPoolExecutor(options.jobs) as pool:
        list(pool.map(lambda change: check(change, options.output), changes))


if __name__ == "__main__":
    main()
