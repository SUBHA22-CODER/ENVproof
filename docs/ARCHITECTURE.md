# Architecture

## Overview

```mermaid
flowchart LR
  dev[Developer] -->|envproof check| cli[CLI]
  gh[GitHub] -->|pull_request webhook| api[API]
  user[Browser] --> web[Dashboard]
  web -->|bearer token, server side| api
  api --> db[(PostgreSQL)]
  api -->|run id| redis[(Redis)]
  redis --> worker[Worker]
  worker --> db
  worker -->|comment, check run| gh
  cli --> engine[Engine]
  worker --> engine
  engine --> sandbox[Disposable container]
```

The CLI and the worker run the same engine. The API never touches repository code.

## Engine

```mermaid
flowchart TD
  A[source.snapshot: files a clone would contain] --> B[units.discover]
  B --> C[manifests: declared layer]
  B --> D[analysis: static half of the observed layer]
  C --> E[sandbox.plan: how to install and test]
  E --> F[sandbox.runner: clean room]
  F -->|installed packages| G[detector]
  F -->|runtime trace| G
  C --> G
  D --> G
  G -->|missing modules| F
  G --> H[verdict: checks, decision, score]
  H --> I[Report]
```

| Module | Responsibility |
|---|---|
| `source` | Lists and reads files safely, and builds the archive for the sandbox |
| `config` | Validates `.envproof.toml` |
| `units` | Finds the Python and Node projects in a repository |
| `manifests` | Parses what is declared. Never executes anything. |
| `analysis` | Finds imports, env reads and hard-coded paths |
| `sandbox.plan` | Chooses the image and the install, build and test commands |
| `sandbox.docker` | Owns every Docker call and every hardening flag |
| `sandbox.runner` | Runs the phases, collects the trace, tries repairs |
| `sandbox.observers` | Code that runs inside the sandbox |
| `detector` | The only place that turns facts into findings |
| `verdict` | The only place that decides and scores |
| `reports` | Rendering |

## Clean-room sequence

```mermaid
sequenceDiagram
  participant R as Runner
  participant S as Container
  R->>S: create (uid 10001, no capabilities, limits)
  R->>S: copy source and observers in
  R->>S: install, network on
  R->>S: probe installed packages
  R->>S: build, network on
  R->>S: move to the offline network
  R->>S: test, observed
  alt packages are missing
    R->>S: reconnect, add candidates, probe
    R->>S: offline again, test again
  end
  R->>S: remove
```

Tests get a temporary folder in memory, which makes suites that write many files or databases several times faster. A
failing run is repeated once, unless the cause is already known. If it then passes, the tests are not reliable and the
verdict is `inconclusive`.

The offline network has an interface but leads nowhere. Without any interface even looking up `localhost` fails, which
breaks test suites that work on every real machine.

### Which projects are checked

The root, and nested projects up to two folders deep, at most four. A root that declares workspaces covers its members.
Anything beyond these limits is listed as not checked, and the verdict is then at best `inconclusive`.

### When tests cannot tell

`detector.blocker` names reasons why failing tests say nothing about the repository: no network, missing browsers, an
unfetched submodule, unreliable tests, no tests found. The verdict is then `inconclusive`, not `failed`.

## Service

| Module | Responsibility |
|---|---|
| `server.settings` | Configuration from the environment |
| `server.db` | Tables and sessions |
| `server.runs` | Run lifecycle: create, claim, finish, sweep |
| `server.auth` | Access tokens and roles |
| `server.api` | HTTP routes |
| `server.webhooks` | Signature check and event handling |
| `server.github` | GitHub App client |
| `server.worker` | Celery tasks: fetch, verify, publish |
| `server.preflight` | A trial analysis in a process with memory and CPU limits, before the worker analyses |
| `server.limits` | Body size and rate limits |
| `server.logs` | JSON logs |

### Run lifecycle

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running: a worker claims it
  queued --> superseded: a newer commit arrives
  running --> completed: a report is stored
  running --> errored: ENVPROOF could not run
  running --> queued: lost worker, fewer than 3 attempts
  running --> errored: lost worker, third attempt
```

A retry checks an old commit again. It does not supersede newer runs, and it comments only if its commit is still the
newest.

`completed` covers every verdict, including `failed`. `errored` means ENVPROOF has no answer.

## Authentication and authorisation

- **GitHub to API:** HMAC-SHA256 over the raw body, compared in constant time. Delivery ids are unique in the database.
- **API clients:** bearer tokens stored as SHA-256 hashes. `viewer` reads, `admin` also creates and retries runs.
- **Dashboard:** keeps the token in an HttpOnly, SameSite=Strict cookie. Browser JavaScript never sees it.
- **Worker to GitHub:** a short-lived installation token, requested per run, passed to git through the environment.

## Trust boundaries

| Input | Trusted? | Handling |
|---|---|---|
| Repository files | No | Parsed on the host, executed only in the sandbox |
| `.envproof.toml` from a PR | No | Validated. Images limited to an allow-list on the server. Suppressions are shown. |
| Runtime trace | No | Can add findings, never produces a pass |
| Command output | No | Bounded, control characters removed, escaped when rendered |
| Webhook body | After the HMAC check | Validated by schema |

## Error handling

- `EnvproofError` messages are safe to show. Anything else is logged and reported as an internal error.
- Infrastructure trouble (Docker, a registry outage, a limit) yields `inconclusive` or `errored`, never `failed`.
- GitHub calls retry on 429 and 5xx. A failed comment does not discard a stored report.

## Deployment

```mermaid
flowchart LR
  subgraph app[Application host]
    proxy[TLS proxy] --> web
    proxy -->|/webhooks| api
    api --- pg[(PostgreSQL)]
    api --- rd[(Redis)]
  end
  subgraph runners[Dedicated runner host]
    worker --> docker[Docker daemon]
  end
  worker --> pg
  worker --> rd
```

The Compose file runs everything on one host for evaluation. Use a separate runner host in production: access to the
Docker socket is equivalent to root. See DEPLOYMENT.md.
