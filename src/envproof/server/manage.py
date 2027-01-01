"""The ``envproof-server`` command."""

from __future__ import annotations

import logging.config
import os
import tempfile
from pathlib import Path
from typing import Annotated

import typer
from alembic import command
from alembic.config import Config as MigrationConfig
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from envproof.server import runs
from envproof.server.auth import create_token
from envproof.server.db import AccessToken, Role, now, session_scope
from envproof.server.logs import config
from envproof.server.settings import get_settings

app = typer.Typer(add_completion=False, no_args_is_help=True, pretty_exceptions_enable=False, help=__doc__)


@app.command()
def migrate() -> None:
    """Bring the database schema up to date."""
    migration = MigrationConfig()
    migration.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    command.upgrade(migration, "head")
    typer.echo("The database is up to date.")


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8000, workers: int = 1) -> None:
    """Run the API."""
    import uvicorn

    if workers > 1:
        # Each process counts for itself. This folder is where /metrics finds the counts of all of them.
        os.environ["PROMETHEUS_MULTIPROC_DIR"] = tempfile.mkdtemp(prefix="envproof-metrics-")

    uvicorn.run(
        "envproof.server.api:create_app",
        factory=True,
        host=host,
        port=port,
        workers=workers,
        log_config=config(get_settings().log_level),
        server_header=False,
    )


@app.command()
def worker(concurrency: int = 2) -> None:
    """Run a worker with the periodic sweep. Needs access to Docker."""
    from celery.signals import setup_logging

    from envproof.server.queue import celery_app

    # With a receiver for this signal Celery leaves logging alone.
    setup_logging.connect(_log, weak=False)
    level = f"--loglevel={get_settings().log_level}"
    celery_app.worker_main(["worker", "--beat", "--schedule=/tmp/envproof-beat", f"--concurrency={concurrency}", level])


def _log(**_: object) -> None:
    logging.config.dictConfig(config(get_settings().log_level))


@app.command("create-token")
def new_token(name: str, role: Role = Role.VIEWER) -> None:
    """Create an access token and print it once."""
    try:
        with session_scope() as session:
            token = create_token(session, name, role)
    except IntegrityError as error:
        typer.echo(f"A token named {name!r} already exists.", err=True)
        raise typer.Exit(1) from error
    typer.echo(token)


@app.command("revoke-token")
def revoke_token(name: str) -> None:
    """Revoke an access token."""
    with session_scope() as session:
        statement = update(AccessToken).where(AccessToken.name == name, AccessToken.revoked_at.is_(None))
        changed = session.execute(statement.values(revoked_at=now())).rowcount  # type: ignore[attr-defined]
    if not changed:
        typer.echo(f"There is no active token named {name!r}.", err=True)
        raise typer.Exit(1)
    typer.echo("Revoked.")


@app.command()
def prune(days: Annotated[int, typer.Option(min=1, help="Keep this many days")] = 90) -> None:
    """Delete finished runs older than a number of days."""
    with session_scope() as session:
        typer.echo(f"Deleted {runs.prune(session, days)} run(s).")


if __name__ == "__main__":
    app()
