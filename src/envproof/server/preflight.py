"""Static analysis under limits. Run as ``python -m envproof.server.preflight FOLDER``."""

from __future__ import annotations

import sys
from pathlib import Path

from envproof.engine import verify
from envproof.errors import EnvproofError

MEMORY = 1536 * 1024 * 1024
CPU_SECONDS = 110


def main(folder: Path) -> None:
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
        resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
    try:
        verify(folder, clean_room=False)
    except EnvproofError:
        return  # the worker meets the same error and reports it properly


if __name__ == "__main__":
    main(Path(sys.argv[1]))
