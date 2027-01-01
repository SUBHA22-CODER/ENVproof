# API

With `ENVPROOF_DOCS=true` the API serves its OpenAPI document at `/openapi.json` and a browser for it at `/docs`. Both are
off by default.

Every `/api/v1` route needs `Authorization: Bearer <token>`.

| Method and path | Role | Purpose |
|---|---|---|
| `GET /healthz` | none | The process is up |
| `GET /readyz` | none | The database and Redis answer |
| `GET /metrics` | none | Prometheus metrics. Keep it off the public internet. |
| `POST /webhooks/github` | HMAC | GitHub events |
| `GET /api/v1/me` | viewer | Name and role of the token |
| `GET /api/v1/repositories` | viewer | Repositories with their latest run |
| `GET /api/v1/runs` | viewer | `repository`, `verdict`, `status`, `limit` (1 to 100), `cursor` |
| `POST /api/v1/runs` | admin | `{"repository": "owner/name", "ref": "main"}`, returns 202 |
| `GET /api/v1/runs/{id}` | viewer | One run with its report |
| `GET /api/v1/runs/{id}/report?format=json\|markdown\|html` | viewer | Download |
| `POST /api/v1/runs/{id}/retry` | admin | A new run of the same commit, returns 202 |

## Errors

`{"detail": "..."}` with these statuses:

| Status | When |
|---|---|
| 400 | A webhook body that is not valid JSON |
| 401 | Missing, unknown or revoked token, or a bad webhook signature |
| 403 | The role is not sufficient |
| 404 | No such run, or no report yet |
| 409 | Retry of a run that has not finished |
| 413 | A request body above 5 MB |
| 422 | Invalid parameters |
| 429 | Too many requests: 120 a minute for each token by default. `Retry-After` says how long to wait. |
| 503 | The queue or database is unavailable |

## Paging

Lists return `{"items": [...], "next_cursor": "..." | null}`, newest first. Pass the cursor back unchanged.
