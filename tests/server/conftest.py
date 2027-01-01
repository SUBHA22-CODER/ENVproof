from __future__ import annotations

import os

import pytest

URL = os.environ.get("ENVPROOF_TEST_DATABASE_URL")
REDIS = os.environ.get("ENVPROOF_TEST_REDIS_URL", "redis://127.0.0.1:6399/0")
SECRET = "webhook-secret-for-tests"


def pytest_collection_modifyitems(items):
    for item in items:
        if "server" in item.path.parts:
            item.add_marker(pytest.mark.postgres)
            if not URL:
                item.add_marker(pytest.mark.skip(reason="ENVPROOF_TEST_DATABASE_URL is not set"))


@pytest.fixture(scope="session")
def database(worker_id):
    """A migrated database of its own for each test process."""
    from sqlalchemy import create_engine, make_url, text

    from envproof.server import db, manage, settings

    url = make_url(URL)
    name = f"envproof_test_{worker_id}"
    with create_engine(url, isolation_level="AUTOCOMMIT").connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {name}"))
    os.environ |= {
        "ENVPROOF_DATABASE_URL": url.set(database=name).render_as_string(hide_password=False),
        "ENVPROOF_REDIS_URL": REDIS,
        "ENVPROOF_GITHUB_WEBHOOK_SECRET": SECRET,
        "ENVPROOF_REQUESTS_PER_MINUTE": "100000",
    }
    settings.get_settings.cache_clear()
    db.get_engine.cache_clear()
    manage.migrate()
    yield
    db.get_engine().dispose()


@pytest.fixture
def clean_db(database):
    from sqlalchemy import text

    from envproof.server.db import session_scope

    with session_scope() as session:
        session.execute(text("TRUNCATE repositories, runs, access_tokens, webhook_deliveries RESTART IDENTITY CASCADE"))


@pytest.fixture
def sent(clean_db, monkeypatch):
    """Run ids the API handed to the queue."""
    from envproof.server import api

    ids = []
    monkeypatch.setattr(api, "dispatch", ids.append)
    return ids


@pytest.fixture
def client(sent):
    from fastapi.testclient import TestClient

    from envproof.server.api import create_app

    with TestClient(create_app()) as value:
        yield value


@pytest.fixture
def tokens(clean_db):
    from envproof.server.auth import create_token
    from envproof.server.db import Role, session_scope

    with session_scope() as session:
        return {role.value: {"Authorization": f"Bearer {create_token(session, role.value, role)}"} for role in Role}


@pytest.fixture
def report():
    from datetime import UTC, datetime

    from envproof.models import Report, Verdict

    return Report(
        tool_version="0.1.0", project="acme/shop", verdict=Verdict.VERIFIED, verdict_reason="It works.", score=100,
        notes=["a\0b"], started_at=datetime.now(UTC), duration_seconds=1,
    )  # fmt: skip
