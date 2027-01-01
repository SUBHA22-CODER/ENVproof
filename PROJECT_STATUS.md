# Project status

**Updated:** 2027-01-01. **Version:** 0.1.0. **Level: MVP-ready.**

It works end to end on one machine, on real repositories. It is not production-ready: it has not met the live GitHub
service, a cloud host, a human security review or a single user.

## Completed

| Task | Accepted when | Evidence |
|---|---|---|
| Discovery, research, architecture | Requirements are testable and decisions recorded | `docs/` |
| Engine and command line | All four fixtures give the expected result in a real container | `tests/sandbox` |
| GitHub Action | Its steps pass a good project and fail a bad one | Run in a Linux container, see `docs/TEST_REPORT.md` |
| API, worker, GitHub App client | Verified against PostgreSQL, Redis and a GitHub stand-in | `tests/server` |
| Dashboard | Each workflow passes in a browser, and WCAG 2.2 AA checks find nothing | `web/e2e` |
| Independent code and security reviews | Each finding is fixed or accepted in writing | `docs/SECURITY_AUDIT.md` |
| Containers, CI file, operations | Fresh install, backup and restore rehearsed | `docs/TEST_REPORT.md` |
| Field experiment | 30 AI-credited commits checked, each failure examined by hand | `docs/EXPERIMENT.md` |

## Blocked: needs the owner

| Item | What is needed |
|---|---|
| Live GitHub check | A registered GitHub App and a public address for its webhook |
| Hosted deployment | A cloud account and approval of the monthly cost |
| Security and conduct contacts | An address in `SECURITY.md` and `CODE_OF_CONDUCT.md` |
| Customer interviews | Conversations with teams that use coding agents. This is the biggest open risk, see R1. |

## Pending

| Priority | Task |
|---|---|
| 1 | Interview ten teams, using the failures from the experiment |
| 2 | Repeat the experiment on private or young repositories, where gaps are likelier than in popular ones |
| 3 | Fetch submodules. Three of 30 commits in the experiment could not be judged without them. |
| 4 | Service containers for tests that need a database, and browser images for Playwright |
| 5 | Report undeclared versions of package managers such as Bun |
| 6 | GitHub sign-in and separate tenants |
| 7 | One virtual machine per run, for hosting strangers' code |

## Known problems

- On Windows, static analysis of 1,000 files takes about 20 s, mostly virus scanning, and misses its 10 s limit. On Linux
  it takes under 3 s.
- On an overloaded worker, tests with tight time limits can fail wrongly. It happened once in 30 runs. Keep
  `WORKER_CONCURRENCY` low.
- A run that hits its time limit is inconclusive even if a test hangs on every machine.
- During an attack on the sign-in page, people who have not signed in within the last hour may have to wait.

## Technical debt

- `detector.py` holds every rule. Split it when a third language arrives.
- The table from import names to package names is maintained by hand.
- The CI workflow passes a linter but has never run on GitHub.
- Container images are pinned by tag and not by digest.

## Testing

See [docs/TEST_REPORT.md](docs/TEST_REPORT.md).
