# Operations

Commands assume that you are in the project folder and use Compose.

## Health

| Check | Meaning |
|---|---|
| `GET /healthz` on the API | The process is up |
| `GET /readyz` on the API | PostgreSQL and Redis answer. 503 names the one that does not. |
| `GET /api/health` on the dashboard | The process is up |
| `docker compose ps` | The state of each service |

The worker has no HTTP port. Judge it by its queue, below.

## Metrics

`GET /metrics` on the API, in Prometheus format. Keep it private.

| Metric | Watch for |
|---|---|
| `envproof_runs{status="queued"}` | Stays above zero while `running` is zero: the worker is down |
| `envproof_runs{status="running"}` | At the concurrency limit for long: add workers |
| `envproof_http_requests_total{status}`, for all API processes together | A rise in 5xx |
| `envproof_webhooks_total{outcome}` | No growth while pull requests are active: GitHub cannot reach you |

## Logs

The API and the worker write one JSON object per line: `time`, `level`, `logger`, `message`, and `exception` when there is
one. Read them with `docker compose logs api worker`. Docker rotates them at 5 files of 10 MB for each service.

Logs never contain tokens, the webhook secret or the output of checked projects. That output is in the report.

## Access

```
docker compose run --rm --no-deps worker envproof-server create-token alice --role viewer
docker compose run --rm --no-deps worker envproof-server revoke-token alice
```

A token is shown once. Only its hash is stored. Revocation takes effect on the next request.

## Backup and recovery

PostgreSQL holds everything of value. Redis holds the queue, which the sweep rebuilds from the database.

Back up:

```
docker compose exec -T postgres pg_dump -U envproof -d envproof --format=custom > envproof.dump
```

Restore into an empty database:

```
docker compose stop api worker web
docker compose exec -T postgres dropdb -U envproof --force envproof
docker compose exec -T postgres createdb -U envproof envproof
docker compose exec -T postgres pg_restore -U envproof -d envproof --exit-on-error < envproof.dump
docker compose up --detach --wait
```

The restore **deletes the current database**. Take a fresh backup before it. Run these commands in bash, because
PowerShell 5 corrupts binary data that passes through `>`.

Schedule the backup daily, keep it on another machine, and rehearse the restore.

Also keep `.env` and `secrets/github-app.pem` in a password manager or secret store. They are not in the dump.

## Retention

`docker compose run --rm --no-deps worker envproof-server prune --days 90` deletes finished runs older than 90 days.
Nothing is deleted on its own. A report is typically 10 to 50 KB.

## Problems

| Symptom | Cause and action |
|---|---|
| Runs stay queued | `docker compose ps worker`, then its logs. The sweep dispatches stranded runs again after 10 minutes. |
| `errored`: the worker was lost | The worker stopped three times during this run, usually for lack of memory. Lower `WORKER_CONCURRENCY` or `ENVPROOF_SANDBOX_MEMORY`. |
| `permission denied` on `/var/run/docker.sock` | `DOCKER_GID` does not match the group of the socket |
| `errored`: could not fetch | The App lacks access to the repository, or the commit was removed by a force push |
| Many `inconclusive` results | Read the reason in one report. Common: tests that need a database, the network or a browser. |
| Checks appear but no comments | The App lacks the permission "Pull requests: read and write" |
| `docker ps` shows old sandboxes | Every sandbox stops itself, and the sweep removes leftovers. `envproof clean` does it at once. |
| The disk fills up | Images accumulate. `docker image prune --all --filter until=168h` on the worker's machine. |

## Rotating secrets

| Secret | How |
|---|---|
| Webhook secret | Change it in GitHub and in `.env`, then `docker compose up --detach api` |
| App private key | Generate a second key, replace the file, restart the worker, then delete the old key in GitHub |
| Access token | Create a new one, then revoke the old one |
| Database password | `ALTER USER envproof PASSWORD '...'` first, then `.env`, then restart everything. Changing `.env` alone has no effect on an existing volume. |
