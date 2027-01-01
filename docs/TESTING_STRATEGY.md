# Testing strategy

The costliest mistakes of this product are a false "verified" and a false accusation. Most tests guard against one of
the two.

| Layer | Folder | What is real | What is replaced |
|---|---|---|---|
| Unit | `tests/unit` | Parsers, detector, scoring, reports, CLI | The clean room, where a test needs its result |
| Sandbox | `tests/sandbox` | Docker, pip, npm, the public registries | Nothing |
| API and worker | `tests/server` | PostgreSQL, Redis, HTTP, git | GitHub, by a fake that checks each request |
| End to end | `web/e2e` | The whole Compose stack in a real browser, with reports from real clean rooms | GitHub |
| Accessibility | `web/e2e` | axe with the WCAG 2.2 AA rules, on desktop and phone | Nothing |
| Performance | `tests/performance` | The limits N8 and N9 | Nothing |
| Security | in all of the above | Hostile input, isolation, roles, signatures | Nothing |
| Field | `experiments` | Real open-source repositories | Nothing |

Every false result from a field run becomes a regression test that names the repository where it appeared.

## Run everything

```
pytest tests/unit -n auto
pytest tests/sandbox -n 4
```

Server tests, with throwaway containers:

```
docker run -d --name envproof-test-pg -e POSTGRES_PASSWORD=test -p 127.0.0.1:5499:5432 postgres:17-alpine
docker run -d --name envproof-test-redis -p 127.0.0.1:6399:6379 redis:8-alpine
export ENVPROOF_TEST_DATABASE_URL=postgresql+psycopg://postgres:test@127.0.0.1:5499/postgres
export ENVPROOF_TEST_REDIS_URL=redis://127.0.0.1:6399/0
pytest tests/server -n 4
```

Each test process gets a database of its own.

Browser tests, with the Compose stack running and seeded. CI does the same, see `.github/workflows/ci.yml`:

```
cd web && npm ci && npx playwright install chromium && npm run test:e2e
```

Limits:

```
python tests/performance/static_analysis.py
docker compose exec -T -e TOKEN="$TOKEN" api python - < tests/performance/api_latency.py
```

## Not covered

- The live GitHub service. It needs a registered App.
- Hosted deployment, sustained load, and recovery of a lost machine.
- Browsers other than Chromium.
