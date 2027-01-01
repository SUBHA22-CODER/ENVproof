# 0007. Celery and Redis for dispatch, PostgreSQL as the source of truth

**Status:** accepted

**Context.** Jobs run for minutes. A PostgreSQL-only queue would remove Redis, but the brief asks for Celery and it
provides time limits and worker management.

**Decision.** Redis carries only a run id. All state is in PostgreSQL. A worker claims a run with a conditional update,
so duplicate delivery is harmless. A periodic sweep re-queues lost runs and fails stuck ones.

**Consequences.** Losing Redis loses no data.
