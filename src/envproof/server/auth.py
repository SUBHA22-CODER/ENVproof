from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from envproof.server.db import AccessToken, Role, now, session_scope

PREFIX = "epf_"


def digest(token: str) -> str:
    # Tokens carry 256 random bits, so a fast hash is enough.
    return hashlib.sha256(token.encode()).hexdigest()


def create_token(session: Session, name: str, role: Role) -> str:
    """Create a token. The value is returned once and never stored."""
    token = PREFIX + secrets.token_urlsafe(32)
    session.add(AccessToken(name=name, token_hash=digest(token), role=role.value))
    return token


def identify(request: Request) -> AccessToken:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token.startswith(PREFIX):
        with session_scope() as session:
            found = session.scalars(
                select(AccessToken).where(AccessToken.token_hash == digest(token), AccessToken.revoked_at.is_(None))
            ).one_or_none()
            if found:
                if found.last_used_at is None or now() - found.last_used_at > timedelta(minutes=5):
                    found.last_used_at = now()
                return found
    raise HTTPException(401, "A valid access token is required.", {"WWW-Authenticate": "Bearer"})


Viewer = Annotated[AccessToken, Depends(identify)]


def require_admin(token: Viewer) -> AccessToken:
    if token.role != Role.ADMIN:
        raise HTTPException(403, "This action needs an admin token.")
    return token


Admin = Annotated[AccessToken, Depends(require_admin)]
