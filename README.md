# ENVPROOF

ENVPROOF checks whether a repository installs, builds, and passes its tests from a clean checkout. When it does not, it
reports what is missing, where the code needs it, and how to fix it.

![A failed run in the ENVPROOF dashboard](docs/images/run.png)

## Table of Contents

- [Problem and Motivation](#problem-and-motivation)
- [Solution](#solution)
- [Core Features](#core-features)
- [System Architecture](#system-architecture)
- [Technology Stack](#technology-stack)
- [Repository Structure](#repository-structure)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Environment Configuration](#environment-configuration)
- [Local Development Setup](#local-development-setup)
- [Usage Examples](#usage-examples)
- [Configuration (`.envproof.toml`)](#configuration-envprooftoml)
- [GitHub Action](#github-action)
- [API Reference](#api-reference)
- [Database](#database)
- [Testing](#testing)
- [Deployment](#deployment)
- [Security Considerations](#security-considerations)
- [Current Limitations](#current-limitations)
- [Roadmap](#roadmap)
- [Contributing](#contributing)
- [License](#license)
- [Maintainer](#maintainer)

## Problem and Motivation

Software often passes on the author's machine—or inside an AI coding agent's sandbox—because of implicit state that is
never written down: a globally installed package, a system binary from Homebrew or `apt`, an exported environment
variable, or an uncommitted local file.

Standard CI pipelines frequently mask these gaps because hosted runners ship with hundreds of preinstalled tools and
cached layers. A study of 300 projects written by AI agents reported that 68.3% worked out of the box
([arXiv:2512.22387](https://arxiv.org/abs/2512.22387)).

ENVPROOF exists to catch undeclared requirements against a genuinely clean environment before the next developer—or a
production build—hits them.

## Solution

ENVPROOF compares three independent layers for each discovered Python or Node.js project (up to 4 units, depth <= 2):

| Layer | Question | Implementation |
|---|---|---|
| Declared | What does the repository say it needs? | Parses manifests, lockfiles, and `.env.example` without executing code (`src/envproof/manifests/`) |
| Observed | What does the code actually use? | Static AST / tokenizer analysis (`src/envproof/analysis/`) plus in-process runtime tracing (`src/envproof/sandbox/observers/`) |
| Clean room | What happens without the author's machine? | Installs, builds, and runs tests inside a disposable, hardened Docker container (`src/envproof/sandbox/`) |

Gaps between layers become structured findings containing layer-attributed evidence, confidence (`confirmed`, `likely`,
`possible`), severity (`error`, `warning`, `info`), and a remediation suggestion. For missing packages, ENVPROOF installs
the candidate inside the sandbox, probes resolution, re-runs the tests, and marks the fix as `proven` only when the
previously failing tests pass.

## Core Features

- **Python & Node.js support:** Python (`pip`, `uv`, `Poetry`, `Pipenv`) and Node.js (`npm`, `pnpm`, `Yarn`).
- **Gap detection:** Identifies missing packages, transitive dependencies, dev dependencies imported at runtime,
  missing/out-of-sync lockfiles, undocumented environment variables, committed `.env` files, missing system tools,
  missing/uncommitted local files, hard-coded personal paths, and network access during tests.
- **Honest verdicts:** Produces `verified`, `failed`, or `inconclusive`—never treating an unrun or blocked check as a
  pass.
- **Transparent scoring:** Deducts points for concrete findings and caps failed runs at `69/100`. Every deduction is
  itemised in the report.
- **Single engine, multiple interfaces:** CLI (`envproof`), composite GitHub Action (`action.yml`), and self-hosted
  service (`envproof-server` API + Celery worker + GitHub App + Next.js dashboard).
- **Multiple report formats:** Terminal text, Markdown (PR comments), JSON (`schema_version: 1`), and self-contained
  HTML (no scripts, strict CSP).
- **Isolated test execution:** Tests run on an offline Docker bridge network (`envproof-offline`) with loopback support
  unless `test_network = true` is explicitly configured.

### Empirical Check

See [docs/EXPERIMENT.md](docs/EXPERIMENT.md) for methodology, raw reports (`experiments/results/`), and caveats. Across
30 merged, AI-credited commits in 10 popular repositories:

- **15** verified
- **5** failed due to real breakage from a clean install (2 of which had green CI at the commit)
- **1** false failure caused by CPU contention on a busy worker host
- **9** inconclusive (missing git submodules, missing Playwright browsers, or 15-minute timeout)

Because the engine was tuned on those repositories during development and the commits were checked weeks to months
after merge, those numbers are an initial signal—not a general benchmark or false-positive guarantee.

## System Architecture

```mermaid
flowchart LR
  cli[CLI / GitHub Action] --> engine[Engine]
  gh[GitHub] -->|pull_request webhook| api[FastAPI API]
  browser[Dashboard User] --> web[Next.js Dashboard]
  web -->|Bearer token, server-side| api
  api --> db[(PostgreSQL)]
  api -->|run id| redis[(Redis)]
  redis --> worker[Celery Worker]
  worker --> db
  worker -->|check run & comment| gh
  worker --> engine
  engine --> room[Disposable Docker Container]
```

### Engine Data Flow

```mermaid
flowchart TD
  A[source.snapshot: clone-equivalent file tree] --> B[units.discover]
  B --> C[manifests: declared layer]
  B --> D[analysis: static observed layer]
  C --> E[sandbox.plan: image & commands]
  E --> F[sandbox.runner: clean room]
  F -->|installed metadata & runtime trace| G[detector]
  C --> G
  D --> G
  G -->|missing modules| F
  G --> H[verdict: checks, decision, score]
  H --> I[Report: text / markdown / json / html]
```

### Clean-Room Lifecycle

```mermaid
sequenceDiagram
  participant R as Runner
  participant S as Sandbox Container
  R->>S: create (uid 10001, cap-drop ALL, limits, envproof-sandbox)
  R->>S: copy source snapshot & read-only observers
  R->>S: install (network on)
  R->>S: probe installed packages (without importing them)
  R->>S: build (network on, observed)
  R->>S: switch to envproof-offline network
  R->>S: run tests (observed, TMPDIR=/ram)
  alt missing modules detected
    R->>S: reconnect, install candidate package, probe
    R->>S: switch offline, re-run tests
  end
  R->>S: force-remove container and volumes
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/adr/](docs/adr/) for design rationale.

## Technology Stack

| Layer | Technologies |
|---|---|
| Engine & CLI | Python 3.11+, `packaging`, `pydantic`, `typer` |
| Service API | FastAPI, Uvicorn, Pydantic Settings, Prometheus client |
| Persistence | PostgreSQL 17, SQLAlchemy 2.1, Alembic, psycopg 3 |
| Background Queue | Celery 5, Redis 8 |
| GitHub Integration | PyJWT (`RS256`), `httpx`, HMAC-SHA256 webhook verification |
| Clean Room | Docker CLI (no Docker SDK dependency) |
| Runtime Observers | Python `sitecustomize.py` audit hook, Node.js `observe.cjs` (`--require`) |
| Web Dashboard | Next.js 16, React 19, TypeScript |
| Testing & Quality | `pytest`, `pytest-xdist`, `pytest-cov`, `ruff`, `mypy --strict`, Playwright, `@axe-core/playwright` |

Exact pinned versions live in [requirements.lock](requirements.lock) and [web/package-lock.json](web/package-lock.json).

## Repository Structure

```text
ENVproof/
├── .github/
│   ├── ISSUE_TEMPLATE/        # Bug report & feature request templates
│   ├── workflows/ci.yml       # Python, sandbox, full-stack E2E, and audit jobs
│   ├── dependabot.yml         # Weekly dependency updates
│   └── PULL_REQUEST_TEMPLATE.md
├── docs/                      # Architecture, specs, audit, experiment, ADRs, screenshots
├── experiments/               # Field experiment scripts, commit list, and raw JSON results
├── scripts/
│   └── seed_demo.py           # Seeds PostgreSQL with real clean-room runs of test fixtures
├── secrets/                   # Mount point for github-app.pem (ignored by Git)
├── src/envproof/
│   ├── manifests/             # Declared layer parsers (Python & Node.js)
│   ├── analysis/              # Static AST/tokenizer analysis & import-to-package mapping
│   ├── sandbox/               # Docker wrapper, phase planner, runner, and observers/
│   ├── reports/               # Terminal, Markdown, and self-contained HTML renderers
│   ├── server/                # FastAPI API, Celery worker, GitHub App client, Alembic migrations
│   ├── cli.py                 # `envproof` CLI entry point
│   ├── config.py              # `.envproof.toml` / `[tool.envproof]` schema
│   ├── detector.py            # Fact-to-finding rules (only place findings are created)
│   ├── engine.py              # Shared `verify()` entry point
│   ├── models.py              # Shared Pydantic report contract (SCHEMA_VERSION = 1)
│   ├── source.py              # Safe git/walk snapshotter and tar builder
│   ├── units.py               # Project discovery (max 4 units, max depth 2)
│   └── verdict.py             # Checks, verdict decision, and scoring
├── tests/
│   ├── fixtures/              # Minimal Python and Node.js test repositories
│   ├── performance/           # API latency (N8) and static analysis (N9) checks
│   ├── sandbox/               # Real Docker isolation and fixture tests
│   ├── server/                # API, webhook, logging, and worker tests
│   └── unit/                  # Parser, detector, scoring, report, CLI, and source tests
├── web/                       # Next.js 16 dashboard with Playwright E2E and axe checks
├── action.yml                 # Composite GitHub Action
├── Dockerfile                 # Multi-stage build for `api` and `worker` images
├── docker-compose.yml         # Local evaluation stack (postgres, redis, migrate, api, worker, web)
├── pyproject.toml             # Packaging, ruff, mypy, and pytest configuration
├── requirements.lock          # Hash-pinned Python dependency lockfile
└── .env.example               # Environment variable template for Docker Compose
```

## Prerequisites

- **CLI (static analysis only):** Python 3.11 or newer.
- **CLI (full clean room):** Python 3.11+ and a running Docker daemon.
- **Self-hosted service (Compose):** Docker with Compose v2 (~5 GB free memory for two concurrent runs).
- **Dashboard development:** Node.js 22 or newer (`web/package.json` specifies `engines.node >= 22`).

## Installation

### CLI only

```bash
pip install .
envproof doctor
```

### Editable install for development

```bash
python -m venv .venv
# Linux / macOS:
source .venv/bin/activate
# Windows PowerShell:
# .venv\Scripts\Activate.ps1

pip install -e ".[server]" ruff mypy pytest pytest-cov pytest-xdist
```

## Environment Configuration

Copy `.env.example` to `.env` before running the Compose stack. Never commit `.env` or files in `secrets/`.

```bash
cp .env.example .env
# Generate a URL-safe password for PostgreSQL:
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Key variables (see [.env.example](.env.example) and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the full table):

| Variable | Default | Purpose |
|---|---|---|
| `POSTGRES_PASSWORD` | required (Compose) | PostgreSQL password used in `ENVPROOF_DATABASE_URL` |
| `ENVPROOF_DATABASE_URL` | local PostgreSQL URL | SQLAlchemy connection string (API, worker) |
| `ENVPROOF_REDIS_URL` | `redis://localhost:6379/0` | Celery broker and rate-limit store (API, worker) |
| `ENVPROOF_PUBLIC_URL` | `http://localhost:3000` | Base URL used in GitHub check/comment links |
| `ENVPROOF_GITHUB_APP_ID` | unset | GitHub App ID (worker) |
| `ENVPROOF_GITHUB_WEBHOOK_SECRET` | unset (webhooks return `503`) | HMAC-SHA256 webhook verification secret (API) |
| `ENVPROOF_GITHUB_PRIVATE_KEY_FILE` | unset | Path to mounted `.pem` key (e.g., `/run/secrets/github-app.pem`) |
| `ENVPROOF_SANDBOX_MEMORY` / `ENVPROOF_SANDBOX_CPUS` | `2g` / `2` | Per-container resource limits |
| `ENVPROOF_ALLOWED_IMAGES` | `[]` | JSON allow-list of custom Docker images a repo may request |
| `WORKER_CONCURRENCY` | `2` | Concurrent Celery tasks per worker |
| `DOCKER_GID` | `0` | Host group ID owning `/var/run/docker.sock` (`0` on Docker Desktop) |
| `ENVPROOF_DOCS` | `false` | Enables `/docs` and `/openapi.json` when `true` |
| `ENVPROOF_INSECURE_COOKIES` | `false` | Allows non-`Secure` cookies on `http://localhost` (e.g., Safari) |

## Local Development Setup

### Option 1: Full stack with Docker Compose

```bash
cp .env.example .env
# Set POSTGRES_PASSWORD (and DOCKER_GID on Linux)
docker compose up --build --detach --wait
docker compose run --rm --no-deps worker envproof-server create-token you --role admin
```

Open `http://localhost:3000` and sign in with the printed `epf_...` token (shown once; only its SHA-256 hash is stored).

### Option 2: Run services directly

Start PostgreSQL 15+ and Redis 7+, export `ENVPROOF_DATABASE_URL` and `ENVPROOF_REDIS_URL`, then:

```bash
pip install -e ".[server]"
envproof-server migrate
envproof-server serve
envproof-server worker   # Linux / macOS; needs access to Docker
cd web && npm ci && npm run dev
```

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for contributor conventions and architecture rules.

## Usage Examples

### CLI commands

```bash
# Check Docker readiness
envproof doctor

# Full clean-room verification
envproof check path/to/project

# Fast static-only check (never returns verified; exit code 2 when no errors)
envproof check path/to/project --static

# Write HTML, Markdown, or JSON reports (repeatable)
envproof check path/to/project --output report.html --output report.json

# Print JSON to stdout, hiding progress messages
envproof check path/to/project --format json --quiet

# Override container limits
envproof check path/to/project --memory 4g --cpus 4

# Include informational notes in terminal output
envproof check path/to/project --verbose

# Remove leftover sandbox containers older than 2 hours
envproof clean --older-than 7200

# Print version
envproof version
```

### Exit codes

| Code | Meaning |
|---|---|
| `0` | `verified` — installs, builds (if configured), and passes tests from a clean state |
| `1` | `failed` — missing requirement, install failure, build failure, or reproducible test failure |
| `2` | `inconclusive` — static-only run, no tests found, blocked by missing network/browsers/submodules, flaky tests, timeout, or skipped units |
| `3` | Tool error — Docker unreachable, invalid `.envproof.toml`, or source tree error |

## Configuration (`.envproof.toml`)

No configuration file is required. Optional overrides go in `.envproof.toml` or `[tool.envproof]` in `pyproject.toml`.
Every override used during a run is recorded in the report's `notes`.

```toml
python = "3.12"
node = "22"
system_packages = ["libpq-dev", "git"]   # Debian package names (max 50)
install = ["pip install -r requirements.txt"]
build = "npm run build"
test = "pytest -m 'not integration'"
env = { API_URL = "http://localhost" }   # Never commit secrets here
test_network = false
install_timeout = 900
test_timeout = 900
ignore = ["missing-env-var:SENTRY_DSN"]  # CODE or CODE:SUBJECT; still shown as suppressed
```

## GitHub Action

```yaml
on: pull_request
permissions:
  contents: read
jobs:
  envproof:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - uses: SUBHA22-CODER/ENVproof@v0.1.0
        with:
          path: .
          fail-on-inconclusive: "false"
          report: envproof-report.html
```

Outputs: `verdict` (`verified`, `failed`, or `inconclusive`). A Markdown summary is appended to `$GITHUB_STEP_SUMMARY`.

## API Reference

All `/api/v1/*` routes require `Authorization: Bearer <token>`. Roles are `viewer` (read) and `admin` (read + create/retry
runs). OpenAPI docs (`/docs` and `/openapi.json`) are disabled unless `ENVPROOF_DOCS=true`.

```bash
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/v1/runs
```

Key endpoints:

| Endpoint | Role | Purpose |
|---|---|---|
| `GET /healthz` | none | Process liveness |
| `GET /readyz` | none | PostgreSQL and Redis readiness |
| `GET /metrics` | none | Prometheus metrics (keep private) |
| `POST /webhooks/github` | HMAC | GitHub `pull_request` and `installation` events |
| `GET /api/v1/me` | viewer | Authenticated token name and role |
| `GET /api/v1/repositories` | viewer | Repositories with latest run |
| `GET /api/v1/runs` | viewer | Filtered, cursor-paginated run list |
| `POST /api/v1/runs` | admin | Queue a run (`202 Accepted`) |
| `GET /api/v1/runs/{id}` | viewer | Run metadata and full JSON report |
| `GET /api/v1/runs/{id}/report?format=json\|markdown\|html` | viewer | Download report attachment |
| `POST /api/v1/runs/{id}/retry` | admin | Queue a new run for the same commit (`202 Accepted`) |

See [docs/API_SPECIFICATION.md](docs/API_SPECIFICATION.md) for status codes and pagination details.

## Database

PostgreSQL 17 with schema migrations managed by Alembic (`src/envproof/server/migrations/`). Four tables store all
durable state: `repositories`, `runs`, `access_tokens`, and `webhook_deliveries`. Redis holds only the Celery task queue
and rate-limit counters; stranded runs are re-dispatched by the periodic sweep task.

```bash
envproof-server migrate
envproof-server prune --days 90
```

See [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) for the ER diagram and index definitions.

## Testing

```bash
# Linting, formatting, and strict type checking
ruff check . && ruff format --check .
mypy

# Unit tests
pytest tests/unit -n auto

# Real Docker sandbox tests (2-3 minutes)
pytest tests/sandbox -n 4

# Server tests (requires PostgreSQL & Redis; see docs/TESTING_STRATEGY.md)
pytest tests/server -n 4

# Static analysis performance check
python tests/performance/static_analysis.py

# Dashboard type check & Playwright E2E + axe WCAG 2.2 AA tests (requires running Compose stack)
cd web && npm run typecheck && npm run test:e2e
```

See [docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md) and [docs/TEST_REPORT.md](docs/TEST_REPORT.md) for the full
verification matrix and latest recorded results.

## Deployment

- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): single-host evaluation, GitHub App setup, reverse proxy routing, dedicated
  worker isolation, and AWS architecture plan (plan not yet executed).
- [docs/OPERATIONS.md](docs/OPERATIONS.md): health checks, Prometheus metrics, structured JSON logs, token management,
  backup/restore, retention, secret rotation, and troubleshooting.

## Security Considerations

ENVPROOF executes untrusted repository code. Before deploying the service, read [docs/SECURITY_AUDIT.md](docs/SECURITY_AUDIT.md):

- Sandboxes run as uid `10001` with `--cap-drop ALL`, `no-new-privileges`, memory/CPU/PID/file-size limits, no host bind
  mounts, and an offline bridge network during tests.
- The API never mounts the Docker socket and never holds the GitHub App private key.
- Repository files are only parsed on the host; symlinks escaping the repository root are refused. Static analysis in
  the worker is preflighted in a separate CPU/memory-limited subprocess.
- Webhook signatures use constant-time HMAC-SHA256 verification; access tokens are stored as SHA-256 hashes; dashboard
  sessions use `HttpOnly`, `SameSite=Strict` cookies with a per-request CSP nonce.
- **Accepted risks:** Containers share the host kernel (not microVMs), the worker controls Docker (root-equivalent on
  that host), install phases have internet access (block private networks and `169.254.169.254` at the firewall), and
  no human penetration test or container image scan has been performed yet.

Report vulnerabilities according to [SECURITY.md](SECURITY.md).

## Current Limitations

- Supports Python and Node.js only.
- Tests requiring external databases, Playwright browsers, git submodules, or live internet access may result in
  `inconclusive` or `failed`.
- Proves tests pass from a clean checkout—not that the tests themselves are comprehensive or bug-free.
- On Windows, static analysis of 1,000 files takes ~20 s (antivirus overhead) vs ~2.8 s on Linux (limit: 10 s).
- GitHub App integration has been tested against a local stand-in, not yet against `github.com`.
- Single-tenant MVP: every `viewer` token can read every repository in the instance.
- No automatic audit log of who created or retried runs.

See [PROJECT_STATUS.md](PROJECT_STATUS.md) for the complete status breakdown.

## Roadmap

Planned next steps tracked in [PROJECT_STATUS.md](PROJECT_STATUS.md):

1. User interviews with teams running AI coding agents to validate the workflow.
2. Expand the field experiment to private and newly created repositories.
3. Fetch git submodules inside the sandbox.
4. Support service containers (databases) and Playwright browser images.
5. Report undeclared versions of package managers such as Bun.
6. Add GitHub sign-in and multi-tenant isolation.
7. Run each untrusted job in an isolated microVM (or gVisor) for public multi-tenant hosting.

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md) before
opening a pull request.

## License

Licensed under the [Apache License 2.0](LICENSE).

## Maintainer

Maintained by [@SUBHA22-CODER](https://github.com/SUBHA22-CODER).
