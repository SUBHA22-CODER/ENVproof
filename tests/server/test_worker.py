"""The worker against a local git repository and a fake GitHub."""

from __future__ import annotations

import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import SecretStr

from envproof.errors import SandboxError
from envproof.server import github, runs, worker
from envproof.server.db import Run, RunStatus, now, session_scope
from envproof.server.github import GitHub, GitHubError
from envproof.server.settings import get_settings

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = KEY.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()


class FakeGitHub:
    def __init__(self):
        self.calls, self.comments, self.checks, self.broken = [], [], {}, set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, body = request.url.path, json.loads(request.content or b"null")
        self.calls.append((request.method, path, body))
        if any(word in path for word in self.broken):
            return httpx.Response(500)
        if path.endswith("/access_tokens"):
            token = request.headers["authorization"].split()[1]
            claims = jwt.decode(token, KEY.public_key(), algorithms=["RS256"], options={"verify_iat": False})
            assert claims["iss"] == "1234"
            return httpx.Response(201, json={"token": "ghs_installation"})
        assert request.headers["authorization"] == "Bearer ghs_installation"
        if "/check-runs" in path:
            if request.method == "POST":
                self.checks[1] = body
                return httpx.Response(201, json={"id": 1})
            self.checks[1] |= body
            return httpx.Response(200, json={})
        if request.method == "GET":
            return httpx.Response(200, json=self.comments)
        if request.method == "POST":
            self.comments.append({"id": 5, "body": body["body"], "performed_via_github_app": {"id": 1234}})
            return httpx.Response(201, json={})
        self.comments[-1]["body"] = body["body"]
        return httpx.Response(200, json={})


@pytest.fixture
def remote(tmp_path):
    """A repository that git can fetch from, and its head commit."""
    source = tmp_path / "remote" / "acme" / "shop.git"
    source.mkdir(parents=True)

    def git(*args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        command = ["git", "-C", str(source), *identity, *args]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    (source / "requirements.txt").write_text("")
    git("add", ".")
    git("commit", "-q", "-m", "one")
    git("config", "uploadpack.allowAnySHA1InWant", "true")
    return (tmp_path / "remote").as_uri(), git("rev-parse", "HEAD")


@pytest.fixture
def setup(clean_db, remote, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "github_url", remote[0])
    monkeypatch.setattr(settings, "github_app_id", "1234")
    monkeypatch.setattr(settings, "github_private_key", SecretStr(PEM))
    monkeypatch.setattr(github.time, "sleep", lambda _: None)
    fake = FakeGitHub()
    return fake, GitHub(settings, httpx.MockTransport(fake)), remote[1]


def queue(sha=None, number=7, installation=99, ref="main"):
    with session_scope() as session:
        repository = runs.get_repository(session, "acme/shop", installation)
        return runs.create(session, repository, ref=ref, commit_sha=sha, pull_request=number, trigger="webhook").id


def load(run_id):
    with session_scope() as session:
        return session.get(Run, run_id)


def test_fetch_verify_and_publish(setup, report, monkeypatch):
    fake, client, sha = setup
    seen = {}

    def verify(folder, **options):
        seen.update(options, files=sorted(p.name for p in folder.iterdir()), folder=folder)
        return report

    monkeypatch.setattr(worker, "verify", verify)
    run_id = queue(sha)
    worker.execute(run_id, client)
    run = load(run_id)
    assert (run.status, run.verdict, run.commit_sha) == (RunStatus.COMPLETED, "verified", sha)
    assert seen["files"] == [".git", "requirements.txt"]
    assert seen["allowed_images"] == frozenset()
    assert not seen["folder"].exists()
    assert fake.checks[1]["conclusion"] == "success"
    assert str(run_id) in fake.comments[0]["body"]
    scope = next(body for _, path, body in fake.calls if path.endswith("access_tokens"))
    assert scope["repositories"] == ["shop"]


def test_comment_is_updated_in_place(setup, report, monkeypatch):
    fake, client, sha = setup
    monkeypatch.setattr(worker, "verify", lambda *_, **__: report)
    worker.execute(queue(sha), client)
    worker.execute(queue(sha), client)
    assert len(fake.comments) == 1


def test_comment_from_someone_else_is_left_alone(setup, report, monkeypatch):
    fake, client, sha = setup
    fake.comments.append({"id": 1, "body": "<!-- envproof-report --> forged", "performed_via_github_app": None})
    monkeypatch.setattr(worker, "verify", lambda *_, **__: report)
    worker.execute(queue(sha), client)
    assert len(fake.comments) == 2
    assert "forged" in fake.comments[0]["body"]


def test_branch_is_resolved_to_a_commit(setup, report, monkeypatch):
    _, client, sha = setup
    monkeypatch.setattr(worker, "verify", lambda *_, **__: report)
    run_id = queue(None, number=None, installation=None)
    worker.execute(run_id, client)
    assert load(run_id).commit_sha == sha


def test_github_outage_keeps_the_result(setup, report, monkeypatch):
    fake, client, sha = setup
    fake.broken = {"access_tokens"}
    monkeypatch.setattr(worker, "verify", lambda *_, **__: report)
    run_id = queue(sha)
    worker.execute(run_id, client)
    assert load(run_id).status == RunStatus.COMPLETED
    assert fake.comments == []


@pytest.mark.parametrize(
    ("error", "shown"),
    [(SandboxError("Docker is down."), "Docker is down."), (ValueError("secret detail"), "internal error")],
)
def test_errors_are_recorded_without_details(setup, monkeypatch, error, shown):
    fake, client, sha = setup

    def verify(*_, **__):
        raise error

    monkeypatch.setattr(worker, "verify", verify)
    run_id = queue(sha)
    worker.execute(run_id, client)
    run = load(run_id)
    assert run.status == RunStatus.ERRORED
    assert shown in run.error
    assert "secret detail" not in run.error
    assert fake.checks[1]["conclusion"] == "neutral"


def test_unknown_commit(setup):
    _, client, _ = setup
    run_id = queue("f" * 40)
    worker.execute(run_id, client)
    assert "Could not fetch" in load(run_id).error


def test_token_is_not_in_git_arguments_or_on_disk(setup, monkeypatch, tmp_path):
    calls = []
    real = subprocess.run

    def spy(command, **options):
        calls.append((command, options["env"]))
        return real(command, **options)

    monkeypatch.setattr(worker.subprocess, "run", spy)
    _, _, sha = setup
    folder = tmp_path / "checkout"
    folder.mkdir()
    worker.fetch(get_settings(), load(queue(sha)), "ghs_secret", folder)
    assert "ghs_secret" not in str([c for c, _ in calls])
    assert all("DATABASE" not in str(env) for _, env in calls)
    assert "extraheader" not in (folder / ".git" / "config").read_text()


def test_only_one_worker_claims_a_run(clean_db):
    run_id = queue("a" * 40)

    def claim(_):
        with session_scope() as session:
            return runs.claim(session, run_id) is not None

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(claim, range(8))) == 1


def test_repository_creation_is_safe_in_parallel(clean_db):
    def make(_):
        with session_scope() as session:
            return runs.get_repository(session, "acme/new").id

    with ThreadPoolExecutor(8) as pool:
        assert len(set(pool.map(make, range(16)))) == 1


def test_sweep(clean_db):
    lost, hopeless, recent, forgotten = (queue(number=n) for n in range(1, 5))
    with session_scope() as session:
        old = now() - timedelta(hours=5)
        for run_id, attempts, started in ((lost, 1, old), (hopeless, 3, old), (recent, 1, now())):
            run = session.get(Run, run_id)
            run.status, run.attempts, run.started_at = RunStatus.RUNNING, attempts, started
        session.get(Run, forgotten).created_at = old
    with session_scope() as session:
        again, given_up = runs.sweep(session, timedelta(hours=2), timedelta(minutes=10))
    assert set(again) == {lost, forgotten}
    assert [r.id for r in given_up] == [hopeless]
    states = [load(i).status for i in (lost, hopeless, recent, forgotten)]
    assert states == [RunStatus.QUEUED, RunStatus.ERRORED, RunStatus.RUNNING, RunStatus.QUEUED]


def test_late_result_does_not_overwrite(clean_db, report):
    run_id = queue()
    with session_scope() as session:
        runs.claim(session, run_id)
        assert runs.fail(session, run_id, "lost")
        assert not runs.complete(session, run_id, report)


def test_prune_keeps_active_runs(clean_db):
    done, active = queue(number=1), queue(number=2)
    with session_scope() as session:
        for run_id in (done, active):
            session.get(Run, run_id).created_at = now() - timedelta(days=200)
        session.get(Run, done).status = RunStatus.COMPLETED
    with session_scope() as session:
        assert runs.prune(session, 90) == 1
    assert load(active)


def test_schema_matches_the_models(database):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from envproof.server.db import Base, get_engine

    with get_engine().connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


@pytest.mark.parametrize(("status", "calls"), [(404, 1), (503, 3), (429, 3)])
def test_retries(monkeypatch, status, calls, clean_db):
    monkeypatch.setattr(github.time, "sleep", lambda _: None)
    seen = []

    def respond(request):
        seen.append(request)
        return httpx.Response(status, headers={"retry-after": "1"})

    client = GitHub(get_settings(), httpx.MockTransport(respond))
    with pytest.raises(GitHubError) as error:
        client.start_check("ghs_token", "a/b", "c", "d")
    assert len(seen) == calls
    assert "ghs_token" not in str(error.value)


def test_retry_of_an_old_commit_leaves_the_newest_alone(setup, report, monkeypatch):
    fake, client, sha = setup
    monkeypatch.setattr(worker, "verify", lambda *_, **__: report)
    newest = queue("b" * 40)
    with session_scope() as session:
        repository = runs.get_repository(session, "acme/shop")
        old = runs.create(
            session, repository, ref="main", commit_sha=sha, pull_request=7, trigger=runs.RETRY
        ).id  # fmt: skip
    worker.execute(old, client)
    assert load(newest).status == RunStatus.QUEUED
    assert load(old).status == RunStatus.COMPLETED
    assert fake.comments == []


def test_comment_is_not_repeated_when_the_answer_is_lost(setup, monkeypatch):
    fake, _, _ = setup

    def lossy(request):
        response = fake(request)
        posted = request.method == "POST" and request.url.path.endswith("/comments")
        return httpx.Response(502) if posted and len(fake.comments) == 1 else response

    client = GitHub(get_settings(), httpx.MockTransport(lossy))
    client.upsert_comment("ghs_installation", "acme/shop", 7, "<!-- m -->", "<!-- m --> body")
    assert len(fake.comments) == 1


def test_analysis_that_exceeds_its_limits_ends_the_run(setup, monkeypatch):
    _, client, sha = setup
    monkeypatch.setattr(worker, "ANALYSIS_TIMEOUT", 0.01)
    run_id = queue(sha)
    worker.execute(run_id, client)
    assert load(run_id).status == RunStatus.ERRORED
    assert "too long" in load(run_id).error


def test_settings_error_cannot_add_markup(setup, monkeypatch):
    fake, client, sha = setup

    def refuse(*_, **__):
        raise SandboxError("![x](https://evil.example/p.png) @someone")

    monkeypatch.setattr(worker, "verify", refuse)
    worker.execute(queue(sha), client)
    summary = fake.checks[1]["output"]["summary"]
    assert "![x](" not in summary
    assert "@someone" not in summary
