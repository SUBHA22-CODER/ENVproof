"""Fetch a commit, check it, store the report, tell GitHub."""

from __future__ import annotations

import base64
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path

from celery.exceptions import SoftTimeLimitExceeded
from sqlalchemy import update

from envproof.engine import verify
from envproof.errors import EnvproofError
from envproof.models import Report, Verdict
from envproof.reports import to_markdown
from envproof.reports.markdown import MARKER
from envproof.reports.markdown import text as escape
from envproof.reports.words import VERDICT
from envproof.sandbox import docker
from envproof.server import runs
from envproof.server.db import Run, session_scope
from envproof.server.github import GitHub, GitHubError
from envproof.server.queue import celery_app, dispatch
from envproof.server.settings import Settings, get_settings

logger = logging.getLogger(__name__)
ANALYSIS_TIMEOUT = 120

CONCLUSION = {Verdict.VERIFIED: "success", Verdict.FAILED: "failure", Verdict.INCONCLUSIVE: "neutral"}


class FetchError(EnvproofError):
    """The commit could not be fetched."""


class AnalysisError(EnvproofError):
    """The repository cannot be analysed within the limits."""


@celery_app.task(name="envproof.verify")  # type: ignore[untyped-decorator]
def verify_run(run_id: str) -> None:
    execute(uuid.UUID(run_id))


@celery_app.task(name="envproof.sweep")  # type: ignore[untyped-decorator]
def sweep() -> None:
    settings = get_settings()
    with session_scope() as session:
        stuck = timedelta(seconds=settings.run_timeout + 300)
        waiting, lost = runs.sweep(session, stuck, timedelta(minutes=10))
    for run_id in waiting:
        dispatch(run_id)
    for run in lost:
        client = GitHub(settings)
        publisher = _Publisher(settings, client, run)
        publisher.start()
        publisher.error(run.error or "The worker was lost.")
        client.close()
    docker.sweep(settings.run_timeout * 2)


def execute(run_id: uuid.UUID, github: GitHub | None = None) -> None:
    settings = get_settings()
    with session_scope() as session:
        run = runs.claim(session, run_id)
    if run is None:
        logger.info("Run %s is not waiting, so it was skipped", run_id)
        return
    client = github or GitHub(settings)
    publisher = _Publisher(settings, client, run)
    try:
        publisher.start()
        report = _check(settings, run, publisher.token)
    except EnvproofError as error:
        _fail(run, str(error), publisher)
    except SoftTimeLimitExceeded:
        _fail(run, "The run exceeded its time limit.", publisher)
    except Exception:
        logger.exception("Run %s failed unexpectedly", run_id)
        _fail(run, "ENVPROOF had an internal error.", publisher)
    else:
        with session_scope() as session:
            stored = runs.complete(session, run.id, report)
            latest = runs.is_latest(session, run)
        if stored:
            publisher.finish(report, comment=latest)
    finally:
        if github is None:
            client.close()


def _fail(run: Run, message: str, publisher: _Publisher) -> None:
    with session_scope() as session:
        stored = runs.fail(session, run.id, message)
    if stored:
        publisher.error(message)


def _check(settings: Settings, run: Run, token: str | None) -> Report:
    folder = Path(tempfile.mkdtemp(prefix="envproof-"))
    try:
        sha = fetch(settings, run, token, folder)
        if run.commit_sha is None:
            with session_scope() as session:
                session.execute(update(Run).where(Run.id == run.id).values(commit_sha=sha))
        _preflight(folder)
        limits = docker.Limits(memory=settings.sandbox_memory, cpus=settings.sandbox_cpus)
        allowed = frozenset(settings.allowed_images)
        return verify(folder, project=run.repository.full_name, limits=limits, allowed_images=allowed)
    finally:
        shutil.rmtree(folder, onerror=_force)


def _preflight(folder: Path) -> None:
    """Analyse the repository once in a process of its own, with limits on time and memory.

    Analysis parses hostile input. An input that exhausts it ends here and not in the worker, which then goes on to
    repeat an analysis that is known to fit.
    """
    environment = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TEMP") if k in os.environ}
    command = [sys.executable, "-m", "envproof.server.preflight", str(folder)]
    try:
        done = subprocess.run(
            command, env=environment, cwd=tempfile.gettempdir(), capture_output=True, timeout=ANALYSIS_TIMEOUT,
            check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired as error:
        raise AnalysisError("Analysing the code took too long.") from error
    if done.returncode != 0:
        logger.warning("Preflight ended with %s: %s", done.returncode, done.stderr[-500:].decode("utf-8", "replace"))
        raise AnalysisError("Analysing the code needed too much memory or time.")


def _force(function, path, _) -> None:  # type: ignore[no-untyped-def]
    """Git marks its objects read-only, which stops removal on Windows."""
    try:
        os.chmod(path, 0o700)
        function(path)
    except OSError:
        logger.warning("Could not remove %s", path)


def fetch(settings: Settings, run: Run, token: str | None, folder: Path) -> str:
    """Fetch one commit without history, hooks, submodules or credentials on disk."""
    environment = {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "HOME": os.devnull,  # the checkout must not supply a git configuration
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_LFS_SKIP_SMUDGE": "1",
        "GIT_CONFIG_COUNT": "0",
    }
    if token:
        # Passed through the environment so that it is not visible in the process list.
        credentials = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        github_url = settings.github_url.rstrip("/")
        environment |= {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"http.{github_url}/.extraheader",
            "GIT_CONFIG_VALUE_0": f"Authorization: Basic {credentials}",
        }
    target = run.commit_sha or run.ref
    if run.pull_request and not run.commit_sha:
        target = f"refs/pull/{run.pull_request}/head"

    def git(*args: str) -> str:
        command = ["git", "-c", "core.hooksPath=/dev/null", "-C", str(folder), *args]
        try:
            result = subprocess.run(
                command, env=environment, capture_output=True, text=True, timeout=settings.clone_timeout, check=False
            )
        except subprocess.TimeoutExpired as error:
            raise FetchError("Fetching the commit took too long.") from error
        if result.returncode != 0:
            logger.warning("git %s failed: %s", args[0], result.stderr[-500:])
            raise FetchError(f"Could not fetch {target} from {run.repository.full_name}.")
        return result.stdout

    git("init", "--quiet")
    url = f"{settings.github_url.rstrip('/')}/{run.repository.full_name}.git"
    git("fetch", "--quiet", "--depth", "1", "--no-tags", "--no-recurse-submodules", "--", url, target)
    git("checkout", "--quiet", "--detach", "FETCH_HEAD")
    return git("rev-parse", "HEAD").strip()


class _Publisher:
    """Reports to GitHub when the app is installed. A GitHub failure never discards a result."""

    def __init__(self, settings: Settings, github: GitHub, run: Run) -> None:
        self.settings, self.github, self.run = settings, github, run
        self.token: str | None = None
        self.check_id = run.check_run_id
        self.link = f"{settings.public_url.rstrip('/')}/runs/{run.id}"

    def start(self) -> None:
        installation = self.run.repository.installation_id
        if installation is None or not self.settings.github_ready:
            return
        name = self.run.repository.full_name
        try:
            self.token = self.github.installation_token(installation, name)
            if self.run.commit_sha and self.check_id is None:
                self.check_id = self.github.start_check(self.token, name, self.run.commit_sha, self.link)
                with session_scope() as session:  # so that a later attempt closes the same check
                    session.execute(update(Run).where(Run.id == self.run.id).values(check_run_id=self.check_id))
        except GitHubError as error:
            logger.warning("Run %s: %s", self.run.id, error)

    def finish(self, report: Report, *, comment: bool) -> None:
        body = to_markdown(report, link=self.link)
        self._close(CONCLUSION[report.verdict], f"{VERDICT[report.verdict]}: {report.verdict_reason}", body)
        number = self.run.pull_request
        if self.token and number and comment:
            try:
                self.github.upsert_comment(self.token, self.run.repository.full_name, number, MARKER, body)
            except GitHubError as error:
                logger.warning("Run %s: %s", self.run.id, error)

    def error(self, message: str) -> None:
        self._close("neutral", "ENVPROOF could not run", escape(message))

    def _close(self, conclusion: str, title: str, summary: str) -> None:
        if not (self.token and self.check_id):
            return
        name = self.run.repository.full_name
        try:
            self.github.finish_check(
                self.token, name, self.check_id, conclusion=conclusion, title=title, summary=summary
            )
        except GitHubError as error:
            logger.warning("Run %s: %s", self.run.id, error)
