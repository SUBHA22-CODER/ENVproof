from __future__ import annotations

import hashlib
import hmac
import uuid

from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.orm import Session

from envproof.server import runs
from envproof.server.db import Repository

ACTIONS = {"opened", "reopened", "synchronize", "ready_for_review"}


class _Installation(BaseModel):
    id: int


class _Repository(BaseModel):
    full_name: str = Field(pattern=r"^[\w.-]+/[\w.-]+$", max_length=200)


class _Head(BaseModel):
    sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    ref: str = Field(max_length=255)


class _PullRequest(BaseModel):
    number: int
    draft: bool = False
    head: _Head


class PullRequestEvent(BaseModel):
    action: str
    installation: _Installation
    repository: _Repository
    pull_request: _PullRequest


class InstallationEvent(BaseModel):
    action: str
    installation: _Installation


def signature_is_valid(secret: str, body: bytes, header: str | None) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), (header or "").encode("utf-8", "replace"))


def handle(session: Session, event: str, body: bytes) -> uuid.UUID | None:
    """Apply an event. Returns the id of a run to dispatch. Raises ValidationError for a malformed body."""
    if event == "pull_request":
        data = PullRequestEvent.model_validate_json(body)
        if data.action not in ACTIONS or data.pull_request.draft:
            return None
        repository = runs.get_repository(session, data.repository.full_name, data.installation.id)
        pull = data.pull_request
        run = runs.create(
            session,
            repository,
            ref=pull.head.ref,
            commit_sha=pull.head.sha,
            pull_request=pull.number,
            trigger="webhook",
        )
        return run.id
    if event == "installation":
        gone = InstallationEvent.model_validate_json(body)
        if gone.action in ("deleted", "suspend"):
            statement = update(Repository).where(Repository.installation_id == gone.installation.id)
            session.execute(statement.values(installation_id=None))
    return None
