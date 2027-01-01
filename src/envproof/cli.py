"""The ``envproof`` command."""

from __future__ import annotations

import os
import sys
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from envproof import __version__
from envproof.engine import verify
from envproof.errors import EnvproofError
from envproof.models import Report, Verdict
from envproof.reports import to_html, to_markdown, to_terminal
from envproof.sandbox import docker

app = typer.Typer(add_completion=False, no_args_is_help=True, pretty_exceptions_enable=False, help=__doc__)
EXIT = {Verdict.VERIFIED: 0, Verdict.FAILED: 1, Verdict.INCONCLUSIVE: 2}
TOOL_ERROR = 3


class Format(StrEnum):
    TEXT = "text"
    JSON = "json"
    MARKDOWN = "markdown"
    HTML = "html"


def render(report: Report, kind: Format, *, verbose: bool = False) -> str:
    if kind is Format.JSON:
        return report.model_dump_json(indent=2)
    if kind is Format.MARKDOWN:
        return to_markdown(report)
    if kind is Format.HTML:
        return to_html(report)
    return to_terminal(report, verbose=verbose)


@app.command()
def check(
    path: Annotated[Path, typer.Argument(help="Project to check")] = Path(),
    static: Annotated[
        bool, typer.Option("--static", help="Skip the clean room. Never gives a verified result.")
    ] = False,
    kind: Annotated[Format, typer.Option("--format", "-f", help="What to print")] = Format.TEXT,
    output: Annotated[
        list[Path] | None, typer.Option("--output", "-o", help="Also write a report: .json, .md or .html. Repeatable.")
    ] = None,
    memory: Annotated[str, typer.Option(help="Memory limit for the sandbox")] = "2g",
    cpus: Annotated[str, typer.Option(help="CPU limit for the sandbox")] = "2",
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Show notes too")] = False,
    quiet: Annotated[bool, typer.Option("--quiet", "-q", help="Hide progress")] = False,
) -> None:
    """Check that a project installs and passes its tests from a clean state.

    Exit codes: 0 verified, 1 failed, 2 inconclusive, 3 ENVPROOF could not run.
    """
    kinds = {".json": Format.JSON, ".md": Format.MARKDOWN, ".html": Format.HTML}
    for target in output or []:
        if target.suffix not in kinds:
            raise typer.BadParameter(f"{target}: use a .json, .md or .html file name")
    try:
        report = verify(
            path,
            clean_room=not static,
            limits=docker.Limits(memory=memory, cpus=cpus),
            say=_hush if quiet else _progress,
        )
    except EnvproofError as error:
        typer.echo(f"envproof: {error}", err=True)
        raise typer.Exit(TOOL_ERROR) from error
    for target in output or []:
        target.write_text(render(report, kinds[target.suffix]), encoding="utf-8")
    _print(render(report, kind, verbose=verbose))
    raise typer.Exit(EXIT[report.verdict])


@app.command()
def doctor() -> None:
    """Check that this machine can run the clean room."""
    if docker.available():
        typer.echo("Docker is ready.")
        return
    typer.echo("Docker is not reachable. Start it, or use 'envproof check --static'.", err=True)
    raise typer.Exit(TOOL_ERROR)


@app.command()
def clean(
    older_than: Annotated[int, typer.Option(help="Age in seconds")] = 7200,
) -> None:
    """Remove sandboxes left behind by an interrupted run."""
    try:
        typer.echo(f"Removed {docker.sweep(older_than)} sandbox(es).")
    except EnvproofError as error:
        typer.echo(f"envproof: {error}", err=True)
        raise typer.Exit(TOOL_ERROR) from error


@app.command()
def version() -> None:
    """Print the version."""
    typer.echo(__version__)


def _progress(message: str) -> None:
    typer.echo(f"  {docker.clean(message)[:200]}", err=True)


def _hush(_: str) -> None:
    return None


def _print(text: str) -> None:
    """Write UTF-8 even where the console uses a legacy code page."""
    sys.stdout.buffer.write(text.encode("utf-8") + os.linesep.encode())
    sys.stdout.flush()


if __name__ == "__main__":
    app()
