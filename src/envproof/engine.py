"""Check one source tree. Every interface calls this and nothing else."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from envproof import __version__, verdict
from envproof.analysis import node as node_analysis
from envproof.analysis import python as python_analysis
from envproof.config import Config, load
from envproof.detector import Detector
from envproof.errors import ConfigError
from envproof.facts import UnitFacts
from envproof.manifests import node as node_manifest
from envproof.manifests import python as python_manifest
from envproof.models import Finding, Report, UnitSummary
from envproof.sandbox import runner
from envproof.sandbox.docker import Limits
from envproof.sandbox.plan import plan_node, plan_python
from envproof.source import SourceTree, snapshot
from envproof.units import Unit, discover


def _silent(_: str) -> None:
    return None


def verify(
    root: Path,
    *,
    project: str | None = None,
    clean_room: bool = True,
    limits: Limits | None = None,
    allowed_images: frozenset[str] | None = None,
    say: Callable[[str], None] = _silent,
) -> Report:
    """Check a checkout.

    ``allowed_images`` limits which images a repository may ask for. Pass it whenever the repository is not trusted to
    choose, as in a hosted service.
    """
    started, clock = datetime.now(UTC), time.monotonic()
    tree = snapshot(root)
    config = load(tree)
    if config.image and allowed_images is not None and config.image not in allowed_images:
        raise ConfigError(f"The image {config.image} is not allowed on this server.")
    units, skipped = discover(tree)
    notes = list(tree.notes) + [
        f"{u.label} was not checked: it is beyond the limit on projects or depth." for u in skipped
    ]
    if overrides := sorted(config.model_fields_set):
        notes.append(f"The repository's own ENVPROOF settings were used: {', '.join(overrides)}.")
    everything: list[UnitFacts] = []
    findings: list[Finding] = []
    summaries: list[UnitSummary] = []
    for unit in units:
        say(f"{unit.label}: reading declarations and code")
        facts = _static(tree, unit, config)
        if clean_room:
            runner.run(facts, tree, config, limits or Limits(), _missing(tree, config), _blocker(tree, config), say)
        detector = Detector(tree, facts, config)
        findings += detector.detect()
        if facts.room:
            facts.room.blocked = detector.blocker()
        everything.append(facts)
        notes += [f"{unit.label}: {note}" for note in facts.plan.notes + facts.declared.problems]
        if isinstance(facts.declared, node_manifest.NodeDeclared) and facts.declared.workspaces:
            notes.append(f"{unit.label}: imports inside workspace packages were not analysed.")
        if facts.static.unparsed:
            notes.append(f"{unit.label}: {len(facts.static.unparsed)} file(s) could not be parsed.")
        room = facts.room
        if room and room.tested and not room.tests_counted:
            notes.append(f"{unit.label}: the test command succeeded, but no count of tests was recognised.")
        summaries.append(
            UnitSummary(
                id=unit.id,
                ecosystem=unit.ecosystem,
                directory=unit.directory,
                image=facts.plan.image,
                image_digest=room.image_digest if room else None,
                declared=len(facts.declared.names()),
                observed=len(detector.observed_packages()),
                installed=room.probe.count if room and room.probe else 0,
            )
        )
    findings = _unique(findings)
    _suppress(findings, config.ignore)
    decision, reason = verdict.decide(everything, findings, len(skipped))
    value, deductions = verdict.score(decision, findings)
    return Report(
        tool_version=__version__,
        project=project or root.resolve().name,
        commit=tree.commit,
        verdict=decision,
        verdict_reason=reason,
        score=value,
        deductions=deductions,
        checks=verdict.checks(everything, findings, len(tree.files)),
        findings=findings,
        units=summaries,
        phases=[p for facts in everything if facts.room for p in facts.room.phases],
        notes=notes,
        started_at=started,
        duration_seconds=round(time.monotonic() - clock, 2),
    )


def _blocker(tree: SourceTree, config: Config) -> runner.Blocker:
    return lambda facts: Detector(tree, facts, config).blocker()


def _missing(tree: SourceTree, config: Config) -> runner.Missing:
    return lambda facts: Detector(tree, facts, config).missing_modules()


def _static(tree: SourceTree, unit: Unit, config: Config) -> UnitFacts:
    excluded = _nested_projects(tree, unit)
    if unit.ecosystem == "python":
        declared = python_manifest.read(tree, unit.directory)
        facts = python_analysis.analyse(tree, unit.directory, excluded)
        return UnitFacts(unit, declared, facts, plan_python(tree, unit, declared, config))
    packages = node_manifest.read(tree, unit.directory)
    scanned = node_analysis.analyse(tree, unit.directory, excluded)
    return UnitFacts(unit, packages, scanned, plan_node(tree, unit, packages, config))


def _nested_projects(tree: SourceTree, unit: Unit) -> frozenset[str]:
    """Directories below a unit that declare their own dependencies."""
    if unit.ecosystem == "python":
        marks = re.compile(r"pyproject\.toml|setup\.py|requirements\.txt")
    else:
        # Deno resolves imports by its own rules, and its settings may be named deno.VARIANT.json.
        marks = re.compile(r"package\.json|deno(\.[\w-]+)?\.jsonc?")
    paths = [PurePosixPath(p) for p in tree.under(unit.directory)]
    parents = {str(p.parent) for p in paths if marks.fullmatch(p.name)}
    return frozenset(parents - {unit.directory, "."} - {"requirements"})


def _unique(findings: list[Finding]) -> list[Finding]:
    seen: dict[tuple[str, str], Finding] = {}
    for finding in findings:
        seen.setdefault((finding.key, finding.unit), finding)
    return list(seen.values())


def _suppress(findings: list[Finding], rules: list[str]) -> None:
    for finding in findings:
        finding.suppressed = finding.code.value in rules or finding.key in rules
