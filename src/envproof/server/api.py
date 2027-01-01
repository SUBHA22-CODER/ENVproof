from __future__ import annotations

import base64
import binascii
import contextlib
import logging
import os
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from kombu.exceptions import OperationalError as QueueError
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, CollectorRegistry, Counter, Gauge, generate_latest
from prometheus_client.multiprocess import MultiProcessCollector
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import func, select, text, tuple_
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import defer

from envproof import __version__
from envproof.models import Report, Verdict
from envproof.reports import to_html, to_markdown
from envproof.server import runs, webhooks
from envproof.server.auth import Admin, Viewer
from envproof.server.db import ACTIVE, Repository, Run, RunStatus, session_scope
from envproof.server.limits import BodyLimit, RateLimit
from envproof.server.queue import dispatch
from envproof.server.settings import get_settings

logger = logging.getLogger(__name__)
METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}  # clients can send any word as a method
REQUESTS = Counter("envproof_http_requests_total", "HTTP requests", ["method", "route", "status"])
UNFINISHED = Gauge("envproof_runs", "Runs that have not finished", ["status"], multiprocess_mode="mostrecent")
WEBHOOKS = Counter("envproof_webhooks_total", "GitHub webhooks", ["event", "outcome"])


class RunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    repository: str
    ref: str
    commit_sha: str | None
    pull_request: int | None
    trigger: str
    status: RunStatus
    verdict: Verdict | None
    score: int | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class RunDetail(RunSummary):
    report: dict[str, Any] | None


class RunPage(BaseModel):
    items: list[RunSummary]
    next_cursor: str | None


class RepositorySummary(BaseModel):
    full_name: str
    app_installed: bool
    latest_run: RunSummary | None


class NewRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    repository: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}$")
    ref: str = Field(default="HEAD", pattern=r"^[A-Za-z0-9][A-Za-z0-9_./-]{0,254}$")


class Identity(BaseModel):
    name: str
    role: str


class ReportFormat(StrEnum):
    JSON = "json"
    MARKDOWN = "markdown"
    HTML = "html"


def _summary(run: Run) -> RunSummary:
    return RunSummary.model_validate(_fields(run))


def _fields(run: Run) -> dict[str, Any]:
    names = set(RunSummary.model_fields) - {"repository"}
    return {name: getattr(run, name) for name in names} | {"repository": run.repository.full_name}


def _encode_cursor(run: Run) -> str:
    return base64.urlsafe_b64encode(f"{run.created_at.isoformat()}|{run.id}".encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        moment, _, identifier = base64.urlsafe_b64decode(cursor.encode()).decode().partition("|")
        parsed = datetime.fromisoformat(moment)
        if parsed.tzinfo is None:
            raise ValueError
        return parsed, uuid.UUID(identifier)
    except (ValueError, binascii.Error) as error:
        raise HTTPException(422, "The cursor is not valid.") from error


def _send(run_id: uuid.UUID) -> None:
    """Dispatch a stored run. If the queue is down the sweep picks it up later."""
    try:
        dispatch(run_id)
    except (QueueError, RedisError, OSError):
        logger.warning("Run %s is stored but the queue is unavailable", run_id)


def _find(session: Any, run_id: uuid.UUID) -> Run:
    run = session.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "There is no such run.")
    return run  # type: ignore[no-any-return]


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ENVPROOF",
        version=__version__,
        docs_url="/docs" if settings.docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs else None,
    )
    redis = Redis.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1)
    app.add_middleware(RateLimit, redis=redis, per_minute=settings.requests_per_minute)
    app.add_middleware(BodyLimit)

    @app.middleware("http")
    async def observe(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        route = getattr(request.scope.get("route"), "path", "unmatched")
        method = request.method if request.method in METHODS else "other"
        REQUESTS.labels(method, route, response.status_code).inc()
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(OperationalError)
    async def database_down(_: Request, error: OperationalError) -> JSONResponse:
        logger.error("Database unavailable: %s", type(error.orig).__name__)
        return JSONResponse({"detail": "The database is unavailable."}, 503)

    @app.get("/healthz", tags=["operations"])
    def healthz() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/readyz", tags=["operations"])
    async def readyz() -> JSONResponse:
        def database() -> None:
            with session_scope() as session:
                session.execute(text("SELECT 1"))

        state = {"database": "ok", "redis": "ok"}
        try:
            await run_in_threadpool(database)
        except OperationalError:
            state["database"] = "unavailable"
        try:
            await redis.get("envproof:ready")
        except (RedisError, OSError):
            state["redis"] = "unavailable"
        return JSONResponse(state, 200 if set(state.values()) == {"ok"} else 503)

    @app.get("/metrics", tags=["operations"])
    def metrics() -> Response:
        with contextlib.suppress(OperationalError), session_scope() as session:
            for status, count in runs.active(session).items():
                UNFINISHED.labels(status).set(count)
        registry = REGISTRY
        if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
            registry = CollectorRegistry()
            MultiProcessCollector(registry)  # type: ignore[no-untyped-call]
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.post("/webhooks/github", status_code=202, tags=["github"])
    async def github(request: Request) -> dict[str, str]:
        secret = settings.github_webhook_secret
        if secret is None:
            raise HTTPException(503, "The webhook secret is not configured.")
        body = await request.body()
        if not webhooks.signature_is_valid(secret.get_secret_value(), body, request.headers.get("x-hub-signature-256")):
            raise HTTPException(401, "The signature is not valid.")
        event = request.headers.get("x-github-event", "")
        delivery = request.headers.get("x-github-delivery", "")[:100]
        if not delivery:
            raise HTTPException(400, "The delivery id is missing.")
        outcome = await run_in_threadpool(_receive, event, delivery, body)
        label = event if event in ("pull_request", "installation", "ping") else "other"
        WEBHOOKS.labels(label, outcome).inc()
        return {"result": outcome}

    @app.get("/api/v1/me", tags=["runs"])
    def me(token: Viewer) -> Identity:
        return Identity(name=token.name, role=token.role)

    @app.get("/api/v1/repositories", tags=["runs"])
    def repositories(_: Viewer) -> list[RepositorySummary]:
        with session_scope() as session:
            ranked = select(
                Run.id,
                func.row_number()
                .over(partition_by=Run.repository_id, order_by=(Run.created_at.desc(), Run.id.desc()))
                .label("place"),
            ).subquery()
            latest = {
                run.repository_id: run
                for run in session.scalars(
                    select(Run)
                    .join(ranked, ranked.c.id == Run.id)
                    .where(ranked.c.place == 1)
                    .options(defer(Run.report))
                )
            }
            found = session.scalars(select(Repository).order_by(Repository.full_name).limit(500))
            return [
                RepositorySummary(
                    full_name=r.full_name,
                    app_installed=r.installation_id is not None,
                    latest_run=_summary(latest[r.id]) if r.id in latest else None,
                )
                for r in found
            ]

    @app.get("/api/v1/runs", tags=["runs"])
    def list_runs(
        _: Viewer,
        repository: Annotated[str | None, Query(max_length=200)] = None,
        verdict: Verdict | None = None,
        status: RunStatus | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=200)] = None,
    ) -> RunPage:
        query = select(Run).options(defer(Run.report)).order_by(Run.created_at.desc(), Run.id.desc())
        if repository:
            query = query.join(Repository).where(Repository.full_name == repository.lower())
        if verdict:
            query = query.where(Run.verdict == verdict.value)
        if status:
            query = query.where(Run.status == status.value)
        if cursor:
            query = query.where(tuple_(Run.created_at, Run.id) < _decode_cursor(cursor))
        with session_scope() as session:
            found = list(session.scalars(query.limit(limit + 1)))
            page = found[:limit]
            more = _encode_cursor(page[-1]) if len(found) > limit else None
            return RunPage(items=[_summary(r) for r in page], next_cursor=more)

    @app.post("/api/v1/runs", status_code=202, tags=["runs"])
    def create_run(body: NewRun, _: Admin) -> RunSummary:
        with session_scope() as session:
            run = runs.create(session, runs.get_repository(session, body.repository), ref=body.ref, trigger="api")
            summary = _summary(run)
        _send(summary.id)
        return summary

    @app.get("/api/v1/runs/{run_id}", tags=["runs"])
    def get_run(run_id: uuid.UUID, _: Viewer) -> RunDetail:
        with session_scope() as session:
            run = _find(session, run_id)
            return RunDetail.model_validate(_fields(run) | {"report": run.report})

    @app.get("/api/v1/runs/{run_id}/report", tags=["runs"])
    def get_report(run_id: uuid.UUID, _: Viewer, format: ReportFormat = ReportFormat.JSON) -> Response:
        with session_scope() as session:
            run = _find(session, run_id)
            if run.report is None:
                raise HTTPException(404, "This run has no report.")
            report = Report.model_validate(run.report)
        suffix = {ReportFormat.JSON: "json", ReportFormat.MARKDOWN: "md", ReportFormat.HTML: "html"}[format]
        headers = {"Content-Disposition": f'attachment; filename="envproof-{run_id}.{suffix}"'}
        if format is ReportFormat.HTML:
            return HTMLResponse(to_html(report), headers=headers)
        if format is ReportFormat.MARKDOWN:
            return PlainTextResponse(to_markdown(report), headers=headers, media_type="text/markdown")
        return Response(report.model_dump_json(indent=2), headers=headers, media_type="application/json")

    @app.post("/api/v1/runs/{run_id}/retry", status_code=202, tags=["runs"])
    def retry(run_id: uuid.UUID, _: Admin) -> RunSummary:
        with session_scope() as session:
            old = _find(session, run_id)
            if old.status in ACTIVE:
                raise HTTPException(409, "This run has not finished.")
            run = runs.create(
                session,
                old.repository,
                ref=old.ref,
                commit_sha=old.commit_sha,
                pull_request=old.pull_request,
                trigger=runs.RETRY,
            )
            summary = _summary(run)
        _send(summary.id)
        return summary

    return app


def _receive(event: str, delivery: str, body: bytes) -> str:
    try:
        with session_scope() as session:
            if not runs.record_delivery(session, delivery):
                return "duplicate"
            run_id = webhooks.handle(session, event, body)
    except ValidationError as error:
        raise HTTPException(400, "The payload is not valid.") from error
    if run_id is None:
        return "ignored"
    _send(run_id)
    return "queued"
