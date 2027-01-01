# Database schema

PostgreSQL 17, managed by Alembic (`src/envproof/server/migrations`).

```mermaid
erDiagram
  repositories ||--o{ runs : has
  repositories {
    int id PK
    string full_name UK "owner/name, lower case"
    bigint installation_id "null when the app is not installed"
    timestamptz created_at
  }
  runs {
    uuid id PK
    int repository_id FK
    string commit_sha "full SHA, null until resolved"
    string ref
    int pull_request
    string trigger "webhook, api or retry"
    string status
    int attempts
    string verdict
    int score
    json report
    string error
    bigint check_run_id
    timestamptz created_at
    timestamptz started_at
    timestamptz finished_at
  }
  access_tokens {
    int id PK
    string name UK
    string token_hash UK "SHA-256"
    string role
    timestamptz created_at
    timestamptz last_used_at
    timestamptz revoked_at
  }
  webhook_deliveries {
    string id PK "X-GitHub-Delivery"
    timestamptz received_at
  }
```

## Indexes

| Index | Serves |
|---|---|
| `runs (created_at desc, id desc)` | The run list |
| `runs (repository_id, created_at desc)` | A repository's history |
| `runs (status) where status in ('queued','running')` | The sweep |
| `runs (repository_id, pull_request)` | Superseding older runs of a pull request |

`verdict` and `score` repeat values from `report` so that lists need not read the JSON.

## Retention

Nothing is deleted automatically. `envproof-server prune --days N` removes finished runs and old delivery ids.
