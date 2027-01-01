"""The life of a run. Every state change goes through here."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from envproof.models import Report
from envproof.server.db import ACTIVE, Repository, Run, RunStatus, WebhookDelivery, now

MAX_ATTEMPTS = 3
RETRY = "retry"


def get_repository(session: Session, full_name: str, installation_id: int | None = None) -> Repository:
    """Find or create. Safe when two requests arrive together."""
    name = full_name.lower()
    session.execute(insert(Repository).values(full_name=name, created_at=now()).on_conflict_do_nothing())
    repository = session.scalars(select(Repository).where(Repository.full_name == name)).one()
    if installation_id is not None:
        repository.installation_id = installation_id
    return repository


def create(
    session: Session,
    repository: Repository,
    *,
    ref: str,
    trigger: str,
    commit_sha: str | None = None,
    pull_request: int | None = None,
) -> Run:
    """Queue a run. A new commit supersedes the waiting runs of its pull request, and a retry does not."""
    if pull_request is not None and trigger != RETRY:
        session.execute(
            update(Run)
            .where(Run.repository_id == repository.id, Run.pull_request == pull_request)
            .where(Run.status == RunStatus.QUEUED)
            .values(status=RunStatus.SUPERSEDED, finished_at=now())
        )
    run = Run(repository=repository, ref=ref, trigger=trigger, commit_sha=commit_sha, pull_request=pull_request)
    session.add(run)
    session.flush()
    return run


def claim(session: Session, run_id: uuid.UUID) -> Run | None:
    """Take a queued run. Returns None when another worker has it, so redelivery is harmless."""
    result = session.execute(
        update(Run)
        .where(Run.id == run_id, Run.status == RunStatus.QUEUED)
        .values(status=RunStatus.RUNNING, started_at=now(), attempts=Run.attempts + 1)
    )
    return session.get(Run, run_id) if _changed(result) else None


def complete(session: Session, run_id: uuid.UUID, report: Report) -> bool:
    """Store a report. Returns False when the run is no longer ours to finish."""
    # PostgreSQL text cannot hold NUL, and command output can.
    body = _without_nul(report.model_dump(mode="json"))
    return _finish(session, run_id, RunStatus.COMPLETED, verdict=report.verdict.value, score=report.score, report=body)


def fail(session: Session, run_id: uuid.UUID, message: str) -> bool:
    return _finish(session, run_id, RunStatus.ERRORED, error=message[:2000])


def _finish(session: Session, run_id: uuid.UUID, status: RunStatus, **values: Any) -> bool:
    result = session.execute(
        update(Run)
        .where(Run.id == run_id, Run.status == RunStatus.RUNNING)
        .values(status=status, finished_at=now(), **values)
    )
    return _changed(result)


def is_latest(session: Session, run: Run) -> bool:
    """False when the pull request has moved on to another commit, whose comment this run must not overwrite."""
    pushed = (
        select(Run.commit_sha)
        .where(Run.repository_id == run.repository_id, Run.pull_request == run.pull_request, Run.trigger != RETRY)
        .order_by(Run.created_at.desc(), Run.id.desc())
    )
    newest = session.scalar(pushed.limit(1))
    return newest is None or newest == run.commit_sha


def sweep(session: Session, stuck_after: timedelta, waiting_after: timedelta) -> tuple[list[uuid.UUID], list[Run]]:
    """Recover from lost workers and lost messages. Returns runs to dispatch again, and runs given up on."""
    moment = now()
    stuck = session.scalars(
        select(Run)
        .where(Run.status == RunStatus.RUNNING, Run.started_at < moment - stuck_after)
        .with_for_update(skip_locked=True, of=Run)
    ).all()
    dispatch: list[uuid.UUID] = []
    lost: list[Run] = []
    for run in stuck:
        if run.attempts >= MAX_ATTEMPTS:
            run.status, run.finished_at = RunStatus.ERRORED, moment
            run.error = f"The worker was lost {run.attempts} times."
            lost.append(run)
        else:
            run.status = RunStatus.QUEUED
            dispatch.append(run.id)
    waiting = select(Run.id).where(Run.status == RunStatus.QUEUED, Run.created_at < moment - waiting_after)
    dispatch += [i for i in session.scalars(waiting) if i not in dispatch]
    return dispatch, lost


def record_delivery(session: Session, delivery: str) -> bool:
    """Returns False when this webhook was already handled."""
    statement = insert(WebhookDelivery).values(id=delivery, received_at=now()).on_conflict_do_nothing()
    return session.scalar(statement.returning(WebhookDelivery.id)) is not None


def prune(session: Session, days: int) -> int:
    limit = now() - timedelta(days=days)
    session.execute(delete(WebhookDelivery).where(WebhookDelivery.received_at < limit))
    result = session.execute(delete(Run).where(Run.created_at < limit, Run.status.not_in(ACTIVE)))
    return cast("CursorResult[Any]", result).rowcount


def _changed(result: Any) -> bool:
    return cast("CursorResult[Any]", result).rowcount > 0


def _without_nul(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("\0", "")
    if isinstance(value, list):
        return [_without_nul(v) for v in value]
    if isinstance(value, dict):
        return {k: _without_nul(v) for k, v in value.items()}
    return value


def active(session: Session) -> dict[str, int]:
    """How many runs wait and how many are being checked."""
    waiting = (RunStatus.QUEUED, RunStatus.RUNNING)
    statement = select(Run.status, func.count()).where(Run.status.in_(waiting)).group_by(Run.status)
    counts = {status: count for status, count in session.execute(statement).all()}
    return {status.value: counts.get(status, 0) for status in waiting}
