# Development Guide

Practical guide for working on ENVPROOF locally. For architectural invariants and design rationale, see
[ARCHITECTURE.md](ARCHITECTURE.md) and [adr/](adr/). For test layers and CI parity, see
[TESTING_STRATEGY.md](TESTING_STRATEGY.md).

## Prerequisites

- Python 3.11 or newer
- Docker (required for clean-room runs and `tests/sandbox`)
- Node.js 22 or newer (required for `web/`)
- PostgreSQL 17 and Redis 8 (only needed for `tests/server` or running the service outside Docker Compose)

## Python Setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[server]" ruff mypy pytest pytest-cov pytest-xdist
```

If you only need the CLI engine without the HTTP API/worker dependencies:

```bash
pip install -e .
```

## Dashboard Setup

```bash
cd web
npm ci
npm run dev
```

The dashboard expects the API at `ENVPROOF_API_URL` (defaults to `http://localhost:8000`). On browsers that refuse
`Secure` cookies over `http://localhost`, set `ENVPROOF_INSECURE_COOKIES=true`.

## Running the Service Without Compose

```bash
export ENVPROOF_DATABASE_URL="postgresql+psycopg://postgres:test@127.0.0.1:5432/postgres"
export ENVPROOF_REDIS_URL="redis://127.0.0.1:6379/0"

envproof-server migrate
envproof-server create-token dev-admin --role admin
envproof-server serve            # http://127.0.0.1:8000
envproof-server worker           # Linux or macOS; requires Docker socket access
```

## Key Architectural Rules

1. **Unrun checks never pass.** When evidence is missing or execution is blocked, report `inconclusive`.
2. **Never execute untrusted repository code on the host.** Parse manifests and sources only; run commands strictly
   inside the Docker sandbox.
3. **Treat repository text as hostile.** Escape and sanitize it wherever it is rendered (terminal, Markdown, HTML),
   logged, or passed into shell commands.
4. **Preserve module ownership:**
   - Only `src/envproof/detector.py` creates `Finding` objects.
   - Only `src/envproof/verdict.py` computes checks, verdicts, and scores.
   - Only `src/envproof/sandbox/docker.py` invokes the `docker` CLI.
   - Only `src/envproof/server/runs.py` transitions run status in the database.
5. **Regression tests for false positives:** Name the repository where the false positive occurred.

## Verification Before Opening a Pull Request

```bash
ruff check . && ruff format --check .
mypy
pytest tests/unit -n auto
pytest tests/sandbox -n 4
```

For `web/` changes:

```bash
cd web
npm run typecheck
npm run build
```

## Lockfiles

- Python runtime dependencies are hash-pinned in `requirements.lock` and installed with `--require-hashes` in `Dockerfile`
  and CI.
- Dashboard dependencies are pinned in `web/package-lock.json` and installed with `npm ci`.
