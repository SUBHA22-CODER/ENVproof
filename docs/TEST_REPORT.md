# Test report

**Date:** 2027-01-01. **Version:** 0.1.0. Windows 11 with Docker Desktop (12 CPUs, 8 GB for Docker), unless noted.

| Suite | Result |
|---|---|
| Unit, Windows | 203 passed, 1 skipped (needs symbolic links) |
| Unit, Linux | 200 passed, in an earlier build of the same day |
| Sandbox, real containers | 23 passed |
| API and worker, with PostgreSQL and Redis | 84 passed |
| Dashboard, Chrome, desktop and phone, with axe WCAG 2.2 AA | 20 passed |
| ruff and strict mypy | No findings |
| TypeScript check and production build | Passed |
| `pip-audit`, `npm audit` | No known vulnerabilities |
| CI workflow | Passes actionlint. **Has never run on GitHub.** |

**Coverage:** 84% of lines and branches from the unit and server tests. The sandbox tests run separately and are not
counted, so the Docker modules look worse there (16 to 29%) than they are.

## Limits

| Requirement | Limit | Measured |
|---|---|---|
| N8: API reads, 20 parallel clients, p95 | 200 ms | 187, 111 and 153 ms for the three routes. Run list p95 is close to the limit. |
| N9: static analysis of 1,000 files | 10 s | **Linux: 2.8 s, met. Windows: 20 s, missed.** Nearly all of it is virus scanning as files open. |

## Rehearsed by hand

- Fresh install of the Compose stack from empty volumes, then demo data, sign-in and browser tests.
- Backup and restore with the commands in OPERATIONS.md. The data had the same checksum afterwards.
- A public repository, pallets/itsdangerous, checked through the live queue: verified, 100.
- The steps of the GitHub Action in a Linux container: exit 0 for a good project, 1 for a bad one.

## Not verified

| What | Why |
|---|---|
| GitHub webhooks, checks and comments on github.com | Needs a registered App. Tested against a stand-in. |
| A cloud deployment, TLS, a separate worker machine | Needs an account and costs money |
| Sustained load, many workers, recovery of a lost host | Not run |
| Container image scan, penetration test | Not run |
| Firefox and Safari | Not run |
