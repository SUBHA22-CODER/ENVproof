"""Choose merged commits that credit an AI agent, and record what the project's own CI said about them.

    python experiments/select_changes.py owner/name... > experiments/changes.json

Needs the GitHub CLI, signed in. Reads public data only.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time

PER_REPOSITORY = 3
GOOD = {"success", "neutral", "skipped"}


def gh(path: str, query: str, **fields: str) -> object:
    command = ["gh", "api", "-X", "GET", path, "--jq", query]
    for name, value in fields.items():
        command += ["-f", f"{name}={value}"]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(result.stdout or "null")


def ci(repository: str, sha: str) -> str:
    """ "green" when every check of the commit passed, "red" when one failed, otherwise "unknown"."""
    runs = gh(f"repos/{repository}/commits/{sha}/check-runs", "[.check_runs[].conclusion]", per_page="100")
    if not runs or None in runs:
        return "unknown"
    return "green" if set(runs) <= GOOD else "red"


def main(repositories: list[str]) -> None:
    changes = []
    for repository in repositories:
        found = gh(
            "search/commits",
            "[.items[] | {sha, date: .commit.committer.date, title: (.commit.message | split(\"\\n\")[0])}]",
            q=f'repo:{repository} "Co-Authored-By: Claude"', sort="committer-date", order="desc", per_page="40",
        )  # fmt: skip
        # Spread over time instead of taking only the newest.
        step = max(1, len(found) // PER_REPOSITORY)
        for commit in found[::step][:PER_REPOSITORY]:
            changes.append({"repository": repository, **commit, "ci": ci(repository, commit["sha"])})
        time.sleep(2)  # the search API allows 30 requests a minute
    json.dump(changes, sys.stdout, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
