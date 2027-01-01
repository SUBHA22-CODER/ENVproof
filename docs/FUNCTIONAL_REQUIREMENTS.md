# Functional requirements

"Test" names the file that covers the requirement.

| ID | Requirement | Test |
|---|---|---|
| F1 | Read Python declarations: PEP 621, dependency groups, Poetry, requirements files with `-r`, setup.cfg, literal setup.py | `tests/unit/test_python_manifest.py` |
| F2 | Read Node declarations: package.json, and package-lock, pnpm or yarn lockfiles | `tests/unit/test_node.py` |
| F3 | Extract Python imports with context: optional, type-only, test-only | `tests/unit/test_python_imports.py` |
| F4 | Extract Node imports, ignoring comments and strings | `tests/unit/test_node.py` |
| F5 | Extract environment-variable reads and whether each has a default | `tests/unit/test_envvars.py` |
| F6 | Build a clean room from tracked files only | `tests/unit/test_source.py` |
| F7 | Install with the repository's own declared method | `tests/sandbox/` |
| F8 | Run tests with the network off by default | `tests/sandbox/` |
| F9 | Observe imports, executed programs, env reads, missing files and network attempts at run time | `tests/sandbox/` |
| F10 | Report gaps with evidence, confidence and a fix | `tests/unit/test_detector.py` |
| F11 | Prove dependency fixes by re-running with them applied | `tests/sandbox/` |
| F12 | Produce a score whose every deduction is itemised | `tests/unit/test_scoring.py` |
| F13 | Render terminal, Markdown, JSON and HTML reports | `tests/unit/test_reports.py` |
| F14 | Accept GitHub `pull_request` webhooks, verified and idempotent | `tests/server/test_webhooks.py` |
| F15 | Post one PR comment, updated in place, and a check run | `tests/server/test_worker.py` |
| F16 | REST API to create, list, read, retry and download runs | `tests/server/test_api.py` |
| F17 | Token authentication with viewer and admin roles | `tests/server/test_api.py` |
| F18 | Dashboard covering the same workflows | `web/e2e/` |
