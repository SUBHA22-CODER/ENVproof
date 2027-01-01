"""Fill an empty database with real reports of the test fixtures, and print two access tokens.

Every report comes from an actual clean-room run. Used by the browser tests and for trying the dashboard.
"""

from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from envproof.engine import verify
from envproof.sandbox.docker import Limits
from envproof.server import runs
from envproof.server.auth import create_token
from envproof.server.db import Role, session_scope

FIXTURES = ["py_ok", "node_ok", "node_gaps", "py_gaps"]


def main(folder: Path) -> None:
    def check(name: str):  # type: ignore[no-untyped-def]
        return verify(folder / name, project=f"demo/{name.replace('_', '-')}", limits=Limits(memory="1g"))

    with ThreadPoolExecutor(4) as pool:
        reports = list(pool.map(check, FIXTURES))
    with session_scope() as session:
        for report in reports:
            repository = runs.get_repository(session, report.project)
            run = runs.create(session, repository, ref="main", trigger="demo")
            runs.claim(session, run.id)
            runs.complete(session, run.id, report)
        for role in (Role.ADMIN, Role.VIEWER):
            print(f"ENVPROOF_{role.value.upper()}_TOKEN={create_token(session, f'demo {role.value}', role)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
