# Technology stack

| Concern | Choice | Why |
|---|---|---|
| Engine, CLI, API, worker | Python 3.11+ | The standard library parses Python, and one language covers the product |
| API | FastAPI, Pydantic | Typed contracts and generated OpenAPI |
| Database | PostgreSQL 17, SQLAlchemy 2.1, Alembic | Relational data plus a JSON report column |
| Queue | Celery with Redis | Long jobs, time limits, late acknowledgement |
| Sandbox | Docker CLI | Available on every CI host. No SDK dependency. |
| Runtime observation | `sitecustomize` audit hook; Node `--require` hook | Works unprivileged. See ADR 0003. |
| Dashboard | Next.js 16, React 19, TypeScript | Server-side session handling keeps the API token out of browser JavaScript |
| Metrics | Prometheus client | Plain `/metrics` endpoint |
| Quality | pytest, ruff, mypy, Playwright | |

Versions are pinned in `requirements.lock` and `web/package-lock.json`.
