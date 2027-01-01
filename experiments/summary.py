"""Compare the stored reports with what each project's own CI said.

python experiments/summary.py experiments/changes.json OUTPUT_FOLDER
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path


def main(changes: Path, output: Path) -> None:
    table: Counter[tuple[str, str]] = Counter()
    print("| Commit | Own CI | ENVPROOF | Score | Minutes | Reason |\n|---|---|---|---|---|---|")
    for change in json.loads(changes.read_text("utf-8")):
        name, sha = change["repository"], change["sha"][:10]
        path = output / f"{name.replace('/', '__')}@{sha}.json"
        report = json.loads(path.read_text("utf-8")) if path.exists() else None
        verdict = report["verdict"] if report else "no result"
        table[change["ci"], verdict] += 1
        detail = ["", "", ""]
        if report:
            score = "" if report["score"] is None else str(report["score"])
            detail = [score, f"{report['duration_seconds'] / 60:.1f}", report["verdict_reason"]]
        link = f"[{name}@{sha[:7]}](https://github.com/{name}/commit/{change['sha']})"
        print("|", " | ".join([link, change["ci"], verdict, *detail]), "|")
    print()
    for (ci, verdict), count in sorted(table.items()):
        print(f"CI {ci}, ENVPROOF {verdict}: {count}")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
