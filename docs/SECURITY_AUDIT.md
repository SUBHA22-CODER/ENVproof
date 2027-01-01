# Security audit

**Date:** 2027-01-01. **Version:** 0.1.0.

**Method:** a review of the source by an AI reviewer that did not write it, followed by fixes and regression tests. Plus
isolation tests against real containers, and dependency scans. **This was not a penetration test, and no human security
specialist has reviewed the code.** Get both before you offer this to strangers.

## What is at stake

The worker runs code from pull requests on a machine where it controls Docker. The worst outcome is that such code
escapes the sandbox. Next come GitHub credentials, then the service itself.

## Findings of the review

| # | Severity | Finding | State |
|---|---|---|---|
| 1 | High | A tiny repository with thousands of copies of one large file could exhaust the worker's memory | Fixed: at most 100 MB of text is analysed, and the service analyses first in a separate process with limits |
| 2 | High | Crafted JavaScript made the parser take hours | Fixed: linear scanning, very long lines are skipped, and the same separate process has a CPU limit |
| 3 | Medium | A checked project could learn whether a file exists on the worker | Fixed: absolute paths, `..` and links that leave the repository are refused |
| 4 | Medium | A pull request can change `.envproof.toml` and with it its own check | **Accepted**, see below |
| 5 | Medium | Invented HTTP methods grew the metrics without limit | Fixed: unknown methods share one label |
| 6 | Medium | Guessing tokens at the sign-in page locked everyone out of the dashboard | Reduced: tokens that worked within the last hour are exempt. New sign-ins can still be delayed during an attack. |
| 7 | Low | Text from a settings file reached a GitHub check unescaped | Fixed |
| 8 | Low | `&` in Markdown and a lone carriage return in terminal output were not neutralised | Fixed |

Each fix has a regression test.

The review found no fault in: the webhook signature check, roles, SQL, command construction, token handling, HTML
escaping, cookies and the content security policy.

## Protections, and how each was checked

| Protection | Evidence |
|---|---|
| Repository code runs only in a container: uid 10001, no capabilities, no new privileges, memory, CPU, process and file-size limits | `tests/sandbox/test_isolation.py` |
| No host folder is mounted into the sandbox | same |
| During tests a sandbox reaches neither the internet, the host, the metadata address nor another sandbox | same |
| The host only parses repository files, and never follows a link out of the repository | `tests/unit/test_source.py` |
| Webhooks need a valid HMAC signature, compared in constant time | `tests/server/test_webhooks.py` |
| Access tokens are stored as hashes. Roles are enforced on every route. | `tests/server/test_api.py` |
| The GitHub token is not in process arguments, on disk, in logs or in the sandbox | `tests/server/test_worker.py`, review |
| The API has no access to Docker or to the GitHub private key | `docker-compose.yml` |
| Repository text is escaped in HTML, Markdown and terminal output | `tests/unit/test_reports.py` |
| The dashboard token is in an HttpOnly, SameSite=Strict cookie, with a per-request nonce policy for scripts | `web/e2e/dashboard.spec.ts` |

## Dependency scans

| Scan | Result |
|---|---|
| `pip-audit` on `requirements.lock` | No known vulnerabilities |
| `npm audit` on `web/package-lock.json` | No known vulnerabilities |
| Container image scan | **Not verified.** No scanner was run. |

## Accepted risks

Read these before you deploy.

1. **A container is not a virtual machine.** Sandboxes share the host's kernel. A kernel exploit escapes. Use a dedicated
   worker machine, and virtual machines for tenants who do not trust one another.
2. **The worker controls Docker, which is equal to root** on that machine.
3. **During install the sandbox has network access** and can reach whatever the worker machine can reach, including
   private networks and a cloud metadata address. Block both with a firewall, as [DEPLOYMENT.md](DEPLOYMENT.md) says.
4. **A pull request can configure its own check.** It can replace the test command, just as it can edit its own tests or,
   in most CI systems, its own workflow. The report lists every override. Require a review of `.envproof.toml`, for
   example with CODEOWNERS. Do not treat a green check as proof against a malicious author.
5. **Checked code can forge the runtime trace.** A forged trace can add findings to its own report. It cannot turn a
   failure into a pass.
6. **No disk quota for containers.** Single files are limited to 2 GB, but many files can fill the disk.
7. **Images with `system_packages` are built without memory or process limits.** Names are validated, and packages come
   from Debian.
8. **One instance serves one group.** Every viewer sees every repository.
9. **GitHub's delivery id is not covered by its signature.** Someone who captured a signed request could replay it, which
   starts another check of a commit that was already checked. TLS prevents the capture.
10. **No audit log** of who created or retried a run.
