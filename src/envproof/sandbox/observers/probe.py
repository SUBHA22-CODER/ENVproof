"""Reports what is installed, without importing any of it. Run with the sandbox's interpreter.

Reads module names from standard input, one per line, and prints one JSON object.
"""

import importlib.util
import json
import sys
from importlib import metadata


def main():
    installed, owners = {}, {}
    for dist in metadata.distributions():
        name = dist.metadata["Name"] if dist.metadata else None
        if not name:
            continue
        installed[name] = dist.version
        tops = set((dist.read_text("top_level.txt") or "").split())
        for file in dist.files or []:
            parts = file.parts
            if (
                not parts
                or parts[0].endswith((".dist-info", ".egg-info", ".data"))
                or parts[0] in ("..", "__pycache__")
            ):
                continue
            if len(parts) > 1:
                tops.add(parts[0])
            elif parts[0].endswith((".py", ".so", ".pyd")):
                tops.add(parts[0].split(".")[0])
        for top in tops:
            owners.setdefault(top, []).append(name)
    resolves = {}
    for module in sys.stdin.read().split():
        try:
            resolves[module] = importlib.util.find_spec(module) is not None
        except Exception:
            resolves[module] = module in sys.modules
    json.dump(
        {
            "installed": installed,
            "owners": owners,
            "resolves": resolves,
            "stdlib": sorted(sys.stdlib_module_names),
            "version": sys.version.split()[0],
        },
        sys.stdout,
    )


main()
