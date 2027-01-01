from __future__ import annotations

import secrets
import uuid

import pytest
from kombu.exceptions import OperationalError as QueueError

from envproof.server import api, runs
from envproof.server.auth import digest
from envproof.server.db import AccessToken, Run, RunStatus, now, session_scope


def queue(client, tokens, repository="acme/shop", **extra):
    return client.post("/api/v1/runs", json={"repository": repository, **extra}, headers=tokens["admin"])


def finish(run_id, report):
    with session_scope() as session:
        runs.claim(session, uuid.UUID(run_id))
        assert runs.complete(session, uuid.UUID(run_id), report)


NOBODY = "00000000-0000-4000-8000-000000000000"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/me"), ("GET", "/api/v1/runs"), ("GET", "/api/v1/repositories"), ("POST", "/api/v1/runs"),
        ("GET", f"/api/v1/runs/{NOBODY}"), ("GET", f"/api/v1/runs/{NOBODY}/report"),
        ("POST", f"/api/v1/runs/{NOBODY}/retry"),
    ],
)  # fmt: skip
def test_every_route_needs_a_token(client, method, path):
    assert client.request(method, path).status_code == 401
    assert client.request(method, path, headers={"Authorization": "Bearer epf_wrong"}).status_code == 401


def test_revoked_token(client, tokens):
    with session_scope() as session:
        for token in session.query(AccessToken):
            token.revoked_at = now()
    assert client.get("/api/v1/me", headers=tokens["admin"]).status_code == 401


def test_tokens_are_stored_hashed(tokens):
    value = tokens["admin"]["Authorization"].split()[1]
    with session_scope() as session:
        stored = [t.token_hash for t in session.query(AccessToken)]
    assert digest(value) in stored
    assert value not in stored


def test_viewer_cannot_write(client, tokens, sent):
    assert client.post("/api/v1/runs", json={"repository": "a/b"}, headers=tokens["viewer"]).status_code == 403
    created = queue(client, tokens).json()
    sent.clear()
    assert client.post(f"/api/v1/runs/{created['id']}/retry", headers=tokens["viewer"]).status_code == 403
    assert sent == []


def test_create_read_download_and_retry(client, tokens, sent, report):
    created = queue(client, tokens, "Acme/Shop", ref="main")
    assert created.status_code == 202
    run = created.json()
    assert (run["repository"], run["status"]) == ("acme/shop", "queued")
    assert sent == [uuid.UUID(run["id"])]
    path = f"/api/v1/runs/{run['id']}"
    assert client.get(f"{path}/report", headers=tokens["viewer"]).status_code == 404
    assert client.post(f"{path}/retry", headers=tokens["admin"]).status_code == 409

    finish(run["id"], report)
    detail = client.get(path, headers=tokens["viewer"]).json()
    assert (detail["status"], detail["verdict"], detail["score"]) == ("completed", "verified", 100)
    assert detail["report"]["notes"] == ["ab"]
    for kind, text in (("json", '"verdict"'), ("markdown", "### ENVPROOF"), ("html", "<!doctype html>")):
        response = client.get(f"{path}/report?format={kind}", headers=tokens["viewer"])
        assert response.status_code == 200
        assert text in response.text
        assert "attachment" in response.headers["content-disposition"]
    again = client.post(f"{path}/retry", headers=tokens["admin"])
    assert again.status_code == 202
    assert again.json()["id"] != run["id"]


@pytest.mark.parametrize(
    "body",
    [
        {}, {"repository": "no-slash"}, {"repository": "https://evil.test/a"}, {"repository": "../../etc"},
        {"repository": "a/b", "ref": "--upload-pack=x"}, {"repository": "a/b", "ref": "x y"}, {"repository": "a/b", "x": 1},
        {"repository": "-a/b"}, {"repository": None}, [],
    ],
)  # fmt: skip
def test_invalid_bodies(client, tokens, sent, body):
    assert client.post("/api/v1/runs", json=body, headers=tokens["admin"]).status_code == 422
    assert sent == []


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "verdict=x", "status=x", "cursor=!!", "cursor=YWJj"])
def test_invalid_queries(client, tokens, query):
    assert client.get(f"/api/v1/runs?{query}", headers=tokens["viewer"]).status_code == 422


def test_unknown_run(client, tokens):
    assert client.get(f"/api/v1/runs/{uuid.uuid4()}", headers=tokens["viewer"]).status_code == 404
    assert client.get("/api/v1/runs/not-a-uuid", headers=tokens["viewer"]).status_code == 422


def test_paging_covers_every_run_once(client, tokens):
    expected = [queue(client, tokens, f"acme/r{i}").json()["id"] for i in range(7)][::-1]
    seen, cursor = [], None
    while True:
        query = {"limit": 3} | ({"cursor": cursor} if cursor else {})
        page = client.get("/api/v1/runs", params=query, headers=tokens["viewer"]).json()
        seen += [r["id"] for r in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert seen == expected


def test_filters(client, tokens, report):
    first = queue(client, tokens, "acme/one").json()
    queue(client, tokens, "acme/two")
    finish(first["id"], report)

    def ids(**query):
        response = client.get("/api/v1/runs", params=query, headers=tokens["viewer"])
        return [r["repository"] for r in response.json()["items"]]

    assert ids(verdict="verified") == ["acme/one"]
    assert ids(status="queued") == ["acme/two"]
    assert ids(repository="ACME/two") == ["acme/two"]
    assert ids(repository="' OR 1=1 --") == []


def test_repositories_show_their_latest_run(client, tokens, report):
    finish(queue(client, tokens).json()["id"], report)
    latest = queue(client, tokens).json()
    listing = client.get("/api/v1/repositories", headers=tokens["viewer"]).json()
    assert [(r["full_name"], r["latest_run"]["id"]) for r in listing] == [("acme/shop", latest["id"])]


def test_run_survives_a_queue_outage(client, tokens, monkeypatch):
    def down(_):
        raise QueueError("redis is down")

    monkeypatch.setattr(api, "dispatch", down)
    response = queue(client, tokens)
    assert response.status_code == 202
    with session_scope() as session:
        assert session.get(Run, uuid.UUID(response.json()["id"])).status == RunStatus.QUEUED


def test_operations(client):
    assert client.get("/healthz").json()["status"] == "ok"
    assert client.get("/readyz").json() == {"database": "ok", "redis": "ok"}
    assert "envproof_http_requests_total" in client.get("/metrics").text
    assert client.get("/docs").status_code == 404


def test_database_outage(client, tokens, monkeypatch):
    from sqlalchemy import create_engine

    from envproof.server import db

    dead = create_engine("postgresql+psycopg://x:x@127.0.0.1:1/x")
    monkeypatch.setattr(db, "get_engine", lambda: dead)
    response = client.get("/api/v1/runs", headers=tokens["viewer"])
    assert (response.status_code, response.json()) == (503, {"detail": "The database is unavailable."})
    assert client.get("/readyz").status_code == 503
    assert client.get("/healthz").status_code == 200


def test_large_bodies_are_refused(client, tokens):
    def chunks():
        for _ in range(6):
            yield b"x" * 1024 * 1024

    response = client.post("/webhooks/github", content=chunks())
    assert response.status_code == 413


def test_rate_limit(sent, tokens, monkeypatch):
    from fastapi.testclient import TestClient

    from envproof.server import limits
    from envproof.server.settings import get_settings

    monkeypatch.setattr(get_settings(), "requests_per_minute", 3)
    monkeypatch.setattr(limits.time, "time", lambda: 6_000_000.0 + uuid.uuid4().int % 10**9 * 60)
    fixed = limits.time.time()
    monkeypatch.setattr(limits.time, "time", lambda: fixed)
    with TestClient(api.create_app()) as client:
        codes = [client.get("/api/v1/me", headers=tokens["viewer"]).status_code for _ in range(5)]
        assert codes == [200, 200, 200, 429, 429]
        assert client.get("/healthz").status_code == 200
        guesses = [
            client.get("/api/v1/me", headers={"Authorization": f"Bearer epf_{i}"}).status_code for i in range(30)
        ]
        assert guesses[0] == 401
        assert guesses[-1] == 429


def test_guessing_tokens_does_not_lock_out_valid_ones(sent, tokens, monkeypatch):
    from fastapi.testclient import TestClient

    from envproof.server.settings import get_settings

    monkeypatch.setattr(get_settings(), "requests_per_minute", 5)
    with TestClient(api.create_app(), client=(f"10.{secrets.randbelow(250)}.{secrets.randbelow(250)}.1", 1)) as client:
        assert client.get("/api/v1/me", headers=tokens["viewer"]).status_code == 200
        guesses = [client.get("/api/v1/me", headers={"Authorization": f"Bearer epf_{n}"}) for n in range(8)]
        assert guesses[-1].status_code == 429
        assert client.get("/api/v1/me", headers=tokens["viewer"]).status_code == 200


def test_invented_methods_do_not_grow_the_metrics(client):
    client.request("INVENTED", "/healthz")
    assert "INVENTED" not in client.get("/metrics").text


def test_metrics_show_the_queue(client, sent, tokens):
    queue(client, tokens)
    line = next(x for x in client.get("/metrics").text.splitlines() if x.startswith('envproof_runs{status="queued"}'))
    assert float(line.split()[-1]) >= 1
