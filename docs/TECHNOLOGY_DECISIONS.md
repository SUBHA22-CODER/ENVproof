# Technology decisions

Full records are in [adr/](adr/).

| ADR | Decision |
|---|---|
| [0001](adr/0001-engine-as-library.md) | One engine library behind the CLI, the Action and the service |
| [0002](adr/0002-docker-clean-room.md) | Docker container with files copied in, never mounted |
| [0003](adr/0003-in-process-observation.md) | Observe from inside the interpreter rather than with ptrace or eBPF |
| [0004](adr/0004-verdict-over-score.md) | The verdict decides and the score summarises |
| [0005](adr/0005-proven-fixes.md) | Prove dependency fixes with a second pass |
| [0006](adr/0006-token-auth.md) | Access tokens for the self-hosted MVP, not OAuth |
| [0007](adr/0007-celery-redis-postgres.md) | Celery and Redis for dispatch, PostgreSQL as the source of truth |
