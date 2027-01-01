# ENVPROOF Documentation

This directory holds the technical specifications, operational runbooks, security review, field experiment, and
architecture decision records for ENVPROOF `0.1.0`.

## Architecture & Design

- [ARCHITECTURE.md](ARCHITECTURE.md) — system overview, engine pipeline, clean-room sequence, trust boundaries, and service lifecycle
- [TECH_STACK.md](TECH_STACK.md) — technology choices and rationale
- [TECHNOLOGY_DECISIONS.md](TECHNOLOGY_DECISIONS.md) — summary of key design decisions
- [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) — PostgreSQL schema, ER diagram, indexes, and retention
- [API_SPECIFICATION.md](API_SPECIFICATION.md) — HTTP endpoints, authentication, error statuses, and pagination

### Architecture Decision Records (`adr/`)

- [0001-engine-as-library.md](adr/0001-engine-as-library.md) — One engine library behind every interface
- [0002-docker-clean-room.md](adr/0002-docker-clean-room.md) — Docker container with files copied in
- [0003-in-process-observation.md](adr/0003-in-process-observation.md) — Observe from inside the interpreter
- [0004-verdict-over-score.md](adr/0004-verdict-over-score.md) — The verdict decides and the score summarises
- [0005-proven-fixes.md](adr/0005-proven-fixes.md) — Prove dependency fixes with a second pass
- [0006-token-auth.md](adr/0006-token-auth.md) — Access tokens for the self-hosted MVP
- [0007-celery-redis-postgres.md](adr/0007-celery-redis-postgres.md) — Celery and Redis for dispatch, PostgreSQL as the source of truth

## Development, Deployment & Operations

- [DEVELOPMENT.md](DEVELOPMENT.md) — local setup, repository conventions, and module boundaries
- [DEPLOYMENT.md](DEPLOYMENT.md) — Compose evaluation stack, GitHub App configuration, TLS/routing, and production isolation
- [OPERATIONS.md](OPERATIONS.md) — health checks, metrics, logs, tokens, backup/restore, retention, secret rotation, and troubleshooting

## Quality, Security & Validation

- [TESTING_STRATEGY.md](TESTING_STRATEGY.md) — test layers and how to run each suite
- [TEST_REPORT.md](TEST_REPORT.md) — latest recorded verification results and unverified items
- [SECURITY_AUDIT.md](SECURITY_AUDIT.md) — review findings, protections, dependency scans, and accepted risks
- [EXPERIMENT.md](EXPERIMENT.md) — field experiment across 30 merged AI-credited commits and its limits

## Product & Requirements

- [PRODUCT_SPECIFICATION.md](PRODUCT_SPECIFICATION.md) — product scope and user flows
- [PROJECT_REQUIREMENTS.md](PROJECT_REQUIREMENTS.md) — problem context and requirements
- [FUNCTIONAL_REQUIREMENTS.md](FUNCTIONAL_REQUIREMENTS.md) — testable functional requirements
- [NON_FUNCTIONAL_REQUIREMENTS.md](NON_FUNCTIONAL_REQUIREMENTS.md) — latency, performance, and reliability targets
- [COMPETITIVE_ANALYSIS.md](COMPETITIVE_ANALYSIS.md) — comparison with related tools
- [RISK_REGISTER.md](RISK_REGISTER.md) — tracked product, security, and technical risks
