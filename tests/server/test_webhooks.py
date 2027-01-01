from __future__ import annotations

import hashlib
import hmac
import json
import uuid

import pytest
from sqlalchemy import select

from envproof.server import runs
from envproof.server.db import Repository, Run, RunStatus, session_scope

SECRET = "webhook-secret-for-tests"


def payload(action="opened", sha="a" * 40, number=7, draft=False, name="Acme/Shop"):
    return {
        "action": action,
        "installation": {"id": 99},
        "repository": {"full_name": name},
        "pull_request": {"number": number, "draft": draft, "head": {"sha": sha, "ref": "feature"}},
    }


@pytest.fixture
def post(client):
    def _post(body, event="pull_request", delivery=None, secret=SECRET, signature=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        signed = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        headers = {
            "X-Hub-Signature-256": signature if signature is not None else signed,
            "X-GitHub-Event": event,
            "X-GitHub-Delivery": delivery or str(uuid.uuid4()),
        }
        return client.post("/webhooks/github", content=raw, headers=headers)

    return _post


def stored():
    with session_scope() as session:
        return list(session.scalars(select(Run).order_by(Run.created_at)))


def test_pull_request_is_queued(post, sent):
    assert post(payload()).json() == {"result": "queued"}
    (run,) = stored()
    assert sent == [run.id]
    assert (run.repository.full_name, run.repository.installation_id) == ("acme/shop", 99)
    assert (run.commit_sha, run.pull_request, run.trigger) == ("a" * 40, 7, "webhook")


@pytest.mark.parametrize("signature", ["", "sha256=", "sha256=" + "0" * 64, "sha1=abc", "sha256=\u00e9".encode()])
def test_bad_signature(post, sent, signature):
    assert post(payload(), signature=signature).status_code == 401
    assert stored() == sent == []


def test_wrong_secret(post):
    assert post(payload(), secret="other").status_code == 401


def test_redelivery_is_ignored(post, sent):
    assert post(payload(), delivery="same").json()["result"] == "queued"
    assert post(payload(), delivery="same").json()["result"] == "duplicate"
    assert len(stored()) == len(sent) == 1


@pytest.mark.parametrize("body", [payload(action="closed"), payload(action="labeled"), payload(draft=True)])
def test_irrelevant_actions(post, body):
    assert post(body).json()["result"] == "ignored"
    assert stored() == []


def test_unknown_events_are_ignored(post):
    assert post({"zen": "x"}, event="ping").json()["result"] == "ignored"


@pytest.mark.parametrize(
    "body",
    [b"{", b"[]", b"{}", json.dumps(payload(sha="--evil")).encode(), json.dumps(payload(name="../x/y")).encode()],
)
def test_malformed_payloads(post, body):
    assert post(body).status_code == 400
    assert stored() == []


def test_malformed_delivery_can_be_sent_again(post):
    assert post(b"{}", delivery="d").status_code == 400
    assert post(payload(), delivery="d").json()["result"] == "queued"


def test_new_commit_supersedes_a_waiting_run(post):
    post(payload(sha="a" * 40))
    post(payload(sha="b" * 40, action="synchronize"))
    post(payload(sha="c" * 40, number=8))
    assert [r.status for r in stored()] == [RunStatus.SUPERSEDED, RunStatus.QUEUED, RunStatus.QUEUED]


def test_running_run_is_not_superseded_but_loses_the_comment(post):
    post(payload(sha="a" * 40))
    first = stored()[0]
    with session_scope() as session:
        assert runs.claim(session, first.id)
    post(payload(sha="b" * 40, action="synchronize"))
    with session_scope() as session:
        assert stored()[0].status == RunStatus.RUNNING
        assert not runs.is_latest(session, first)


def test_uninstall_clears_the_installation(post):
    post(payload())
    post({"action": "deleted", "installation": {"id": 99}}, event="installation")
    with session_scope() as session:
        assert session.scalars(select(Repository)).one().installation_id is None
