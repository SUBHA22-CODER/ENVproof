# Deployment

**Status:** the Compose stack below has been built, started and exercised on one machine with Docker Desktop. It has not
been deployed to a cloud provider, and the GitHub App has not been run against github.com. Both need your accounts.

## One machine, for evaluation

You need Docker with Compose, and about 5 GB of memory free for two parallel runs.

1. Copy the settings: `cp .env.example .env`
2. Set `POSTGRES_PASSWORD`. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
3. On Linux, set `DOCKER_GID` to the output of `stat -c %g /var/run/docker.sock`. On Docker Desktop, leave it at `0`.
4. Start: `docker compose up --build --detach --wait`
5. Create a token: `docker compose run --rm --no-deps worker envproof-server create-token you --role admin`
6. Open <http://localhost:3000> and sign in with that token.

Migrations run before the API starts. All ports are bound to `127.0.0.1`.

## GitHub App

Create one under **Settings → Developer settings → GitHub Apps**.

| Setting | Value |
|---|---|
| Webhook URL | `https://YOUR-HOST/webhooks/github` |
| Webhook secret | A long random value, also set as `ENVPROOF_GITHUB_WEBHOOK_SECRET` |
| Repository permissions | Contents: read. Checks: read and write. Pull requests: read and write. |
| Events | Pull request |

Then:

1. Put the App id in `ENVPROOF_GITHUB_APP_ID`.
2. Generate a private key, save it as `secrets/github-app.pem`, and set
   `ENVPROOF_GITHUB_PRIVATE_KEY_FILE=/run/secrets/github-app.pem`. The worker runs as uid 10001 and must be able to read it.
   `secrets/` is ignored by git.
3. Set `ENVPROOF_PUBLIC_URL` to the address of the dashboard. Comments link to it.
4. Restart with `docker compose up --detach` and install the App on one test repository.
5. Open a pull request. Within seconds a check named ENVPROOF should appear as in progress.

If nothing appears, look at **Advanced → Recent Deliveries** in the App's settings. A 401 means that the secrets differ. A
503 means that the secret is not set or that the queue is down.

## Production

Three things change.

**1. TLS and routing.** ENVPROOF does not terminate TLS. Put a proxy in front and expose exactly two things:

| Public path | Goes to |
|---|---|
| `/webhooks/github` | `api:8000` |
| everything else | `web:3000` |

With Caddy:

```
envproof.example.com {
    handle /webhooks/github {
        reverse_proxy 127.0.0.1:8000
    }
    handle {
        reverse_proxy 127.0.0.1:3000
    }
}
```

Do not expose `/metrics`, `/readyz` or `/api`. If API clients need access from outside, route `/api/` as well. In that
case the proxy must set the client address, because the rate limit for unknown tokens counts per address.

**2. The worker gets a machine of its own.** It controls Docker, which is equal to root on that machine, and it runs code
from pull requests. Give that machine:

- no other workloads, and no cloud credentials or instance role
- a firewall that blocks outgoing traffic to your private networks and to `169.254.169.254`. Installs need the public
  internet only. Sandboxes use the Docker networks `envproof-sandbox` and `envproof-offline`.
- network access to PostgreSQL and Redis, over TLS or a private link
- a disk of its own for `/var/lib/docker`, because containers have no disk quota

For tenants who do not trust one another, containers are not a sufficient boundary. Use one short-lived virtual machine
per run, or gVisor.

**3. Managed data stores.** Point `ENVPROOF_DATABASE_URL` and `ENVPROOF_REDIS_URL` at managed PostgreSQL 15+ and Redis 7+
if you have them. Redis needs `maxmemory-policy noeviction`, because it holds the queue.

### On AWS

A plan, **not verified**: an RDS PostgreSQL instance, an ElastiCache Redis instance, the `api` and `web` images on ECS
Fargate behind an Application Load Balancer, and the `worker` on a separate EC2 instance without an instance role, in a
subnet whose security group cannot reach anything but the two data stores and the internet. Fargate cannot run the worker,
because it offers no Docker daemon. This costs money every month, so nothing of it was created.

## Settings

Every setting is an environment variable. [`.env.example`](../.env.example) explains the ones that Compose passes on.

| Variable | Default | Used by |
|---|---|---|
| `ENVPROOF_DATABASE_URL` | a local PostgreSQL | API, worker |
| `ENVPROOF_REDIS_URL` | `redis://localhost:6379/0` | API, worker |
| `ENVPROOF_PUBLIC_URL` | `http://localhost:3000` | worker |
| `ENVPROOF_GITHUB_WEBHOOK_SECRET` | none, webhooks refused | API |
| `ENVPROOF_GITHUB_APP_ID` | none | worker |
| `ENVPROOF_GITHUB_PRIVATE_KEY_FILE` | none | worker |
| `ENVPROOF_GITHUB_API_URL`, `ENVPROOF_GITHUB_URL` | github.com | worker, for GitHub Enterprise Server |
| `ENVPROOF_REQUESTS_PER_MINUTE` | 120 per token | API |
| `ENVPROOF_RUN_TIMEOUT` | 3600 seconds | worker |
| `ENVPROOF_SANDBOX_MEMORY`, `ENVPROOF_SANDBOX_CPUS` | `2g`, `2` | worker |
| `ENVPROOF_ALLOWED_IMAGES` | `[]` | worker |
| `API_WORKERS` (Compose) | 4 processes | API |
| `WORKER_CONCURRENCY` (Compose) | 2 runs | worker |
| `ENVPROOF_DOCS` | `false` | API |
| `ENVPROOF_LOG_LEVEL` | `INFO` | API, worker |
| `ENVPROOF_API_URL` | `http://localhost:8000` | dashboard |
| `ENVPROOF_INSECURE_COOKIES` | `false` | dashboard |

## Upgrade

1. Take a backup. See [OPERATIONS.md](OPERATIONS.md).
2. Get the new version and run `docker compose up --build --detach --wait`. Migrations run first.

Runs in progress get two minutes to finish. Anything still unfinished is put back in the queue by the sweep.

## Roll back

Check out the previous version and start it again. If the release you leave contained a migration, restore the backup
first: older code is not guaranteed to understand a newer schema.
