"""Compare the declared, observed and clean-room layers of one unit."""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from collections.abc import Iterable
from functools import cached_property
from pathlib import PurePosixPath

from envproof.analysis.base import Area, ImportUse, Need, area_of
from envproof.analysis.environment import committed_env_files, documented, is_standard, template_file
from envproof.analysis.mapping import TOOL_TO_DEBIAN, guess_package, normalise
from envproof.config import Config
from envproof.facts import Event, UnitFacts
from envproof.manifests.base import Scope, join
from envproof.manifests.node import NodeDeclared
from envproof.models import Code, Confidence, Evidence, Finding, Fix, FixStatus, Layer, Severity
from envproof.sandbox.runner import package_name
from envproof.source import SourceTree

MAX_EVIDENCE = 5
NODE_BUILTINS = frozenset(
    [
        "assert",
        "async_hooks",
        "buffer",
        "child_process",
        "cluster",
        "console",
        "constants",
        "crypto",
        "dgram",
        "diagnostics_channel",
        "dns",
        "domain",
        "events",
        "fs",
        "http",
        "http2",
        "https",
        "inspector",
        "module",
        "net",
        "os",
        "path",
        "perf_hooks",
        "process",
        "punycode",
        "querystring",
        "readline",
        "repl",
        "stream",
        "string_decoder",
        "sys",
        "timers",
        "tls",
        "trace_events",
        "tty",
        "url",
        "util",
        "v8",
        "vm",
        "wasi",
        "worker_threads",
        "zlib",
        "test",
        "sqlite",
        "sea",
    ]
)
NODE_PROGRAMS = {
    "tsc": "typescript", "ng": "@angular/cli", "vue-cli-service": "@vue/cli-service",
    "react-scripts": "react-scripts",
    "babel": "@babel/cli", "webpack": "webpack-cli", "playwright": "@playwright/test", "biome": "@biomejs/biome",
    **{n: n for n in (
        "jest", "vitest", "mocha", "ava", "tap", "eslint", "prettier", "next", "vite",
        "rollup", "esbuild", "tsup", "tsx", "ts-node", "rimraf", "cross-env", "nodemon", "nyc",
        "c8", "turbo", "parcel", "standard", "xo", "astro", "nuxt",
    )},
}  # fmt: skip
_NPM_NAME = re.compile(r"(@[a-z0-9~-][a-z0-9._~-]*/)?[a-z0-9~][a-z0-9._~-]*$", re.I)
_PY_MISSING = re.compile(r"No module named '?([A-Za-z_]\w*)")
_JS_MISSING = re.compile(r"Cannot find (?:module|package) '([^'\n]+)'")
_COMMAND_MISSING = re.compile(
    r"(?:sh: \d+: |sh: |bash: line \d+: |bash: )([\w.+-]+): (?:command )?not found"
    r"|\[Errno 2\] No such file or directory: '([\w.+-]+)'"
    r"|command '([\w.+-]+)' failed: No such file"
    r"|error: ([\w.+-]+) executable not found|spawn ([\w.+-]+) ENOENT"
)


# Only a lookup of a real name on a machine without network ends like this.
_DNS_ERROR = re.compile(r"Temporary failure in name resolution|EAI_AGAIN")
_NETWORK_ERROR = re.compile(
    r"getaddrinfo|ENOTFOUND|EAI_AGAIN|ENETUNREACH|Network is unreachable|[Nn]ame resolution|Name or service not known"
    r"|NameResolutionError|Max retries exceeded|nodename nor servname|Failed to resolve|fetch failed"
)


class Detector:
    def __init__(self, tree: SourceTree, facts: UnitFacts, config: Config) -> None:
        self.tree, self.facts, self.config = tree, facts, config
        self.unit, self.declared = facts.unit, facts.declared
        self.python = facts.unit.ecosystem == "python"
        self.findings: list[Finding] = []
        self._modules: dict[str, bool] = {}
        self._aliases = None if self.python else _node_aliases(tree, facts.unit.directory)

    # Entry points

    def missing_modules(self) -> list[str]:
        """Modules a fresh install does not provide, for the runner to try out."""
        return sorted(self._missing())

    def detect(self) -> list[Finding]:
        self.findings = []
        self._manifests()
        self._dependencies()
        if self.python:
            self._unused()
        self._local_modules()
        self._environment()
        self._tools()
        self._files()
        self._paths()
        self._network()
        self._phases()
        order = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.INFO: 2}
        return sorted(self.findings, key=lambda f: (order[f.severity], f.code.value, f.subject))

    def observed_packages(self) -> set[str]:
        return set(self._external())

    # Helpers

    def _add(
        self,
        code: Code,
        subject: str,
        title: str,
        severity: Severity,
        confidence: Confidence,
        evidence: Iterable[Evidence] = (),
        fix: Fix | None = None,
    ) -> None:
        self.findings.append(
            Finding(
                code=code,
                subject=subject[:200],
                title=title,
                severity=severity,
                confidence=confidence,
                unit=self.unit.id,
                evidence=list(evidence)[: MAX_EVIDENCE + 2],
                fix=fix,
            )
        )

    @property
    def _tests_failed(self) -> bool:
        return self.facts.room is not None and self.facts.room.tested is False

    def blocker(self) -> str | None:
        """Why failing tests say nothing about the repository, if that is so."""
        if not self._tests_failed:
            return None
        if self.facts.room and self.facts.room.flaky:
            return "they passed when repeated, so they are not reliable"
        output = self._room_output()
        for path in self.tree.submodules:
            if path in output:
                return f"they use the submodule {path}, which ENVPROOF does not fetch"
        if re.search(r"npx playwright install|playwright install` ", output):
            return "they need browsers, which Playwright downloads in a separate step"
        offline = self._events("network") and _NETWORK_ERROR.search(output)
        if not self.config.test_network and (offline or _DNS_ERROR.search(output)):
            return "they need network access, which was off"
        return None

    def _room_output(self) -> str:
        return self.facts.room.output("build", "test") if self.facts.room else ""

    def _events(self, kind: str) -> list[Event]:
        room = self.facts.room
        return [e for e in (room.events + room.test_events if room else []) if e.kind == kind]

    def _external(self) -> dict[str, list[ImportUse]]:
        """Third-party modules by top-level name, with every static use."""
        found: dict[str, list[ImportUse]] = defaultdict(list)
        for use in self.facts.static.imports:
            name = self._python_external(use) if self.python else self._node_external(use)
            if name:
                found[name].append(use)
        return found

    def _python_external(self, use: ImportUse) -> str | None:
        if use.module.startswith("."):
            return None
        top = use.module.split(".")[0]
        probe = self.facts.room.probe if self.facts.room else None
        if top in sys.stdlib_module_names or top == "__future__" or (probe and top in probe.standard):
            return None
        if top.startswith("_") and not guess_package(top)[1]:
            return None  # private to the interpreter, and no package has such a name
        return None if self._locate(use) else top

    def _roots(self, file: str) -> list[str]:
        """Directories from which a file in this unit can import, nearest first."""
        folder = PurePosixPath(file).parent
        roots = [str(p) for p in (folder, *folder.parents)]
        return [*roots, join(self.unit.directory, "src"), "src", "lib", "python"]

    def _locate(self, use: ImportUse) -> tuple[str, bool] | None:
        """Find a first-party module. Returns where its top level is and whether the full path exists."""
        parts = use.module.split(".")
        for root in self._roots(use.file):
            top = join(root, parts[0])
            if self._python_module(top):
                return root, all(self._python_module(join(root, "/".join(parts[: n + 1]))) for n in range(len(parts)))
            if self.tree.exists_only_locally(f"{top}.py") or self.tree.exists_only_locally(f"{top}/__init__.py"):
                return root, False
        probe = self.facts.room.probe if self.facts.room else None
        if probe and probe.resolves.get(parts[0]):
            return None
        # Somewhere else in the repository, reached through a path setting. Shipped code cannot import test helpers.
        places = self._python_names.get(parts[0], set())
        return ("", True) if places and (use.area is not Area.SOURCE or Area.SOURCE in places) else None

    @cached_property
    def _python_names(self) -> dict[str, set[Area]]:
        """Names of Python files and of directories that hold one, with the areas where they occur."""
        found: dict[str, set[Area]] = defaultdict(set)
        for path in self.tree.files:
            if path.endswith(".py"):
                pure, area = PurePosixPath(path), area_of(path, ".")
                found[pure.stem].add(area)
                found[pure.parent.name].add(area)
        return found

    def _python_module(self, path: str) -> bool:
        if path not in self._modules:
            self._modules[path] = any(
                self.tree.has(path + s) for s in (".py", ".pyi", ".pyx", ".c", ".so", ".ipynb")
            ) or any(p.endswith((".py", ".pyi", ".pyx", ".so")) for p in self.tree.under(path))
        return self._modules[path]

    def _node_external(self, use: ImportUse) -> str | None:
        specifier = use.module
        name = package_name(specifier.split("?")[0])
        if specifier.startswith((".", "/", "#", "~", "$", "@/")) or ":" in specifier or not _NPM_NAME.match(name):
            return None
        if name in NODE_BUILTINS or name == self.declared.project_name:
            return None
        aliases, packages = self._aliases or (set(), set())
        if name in packages or any(specifier == a or specifier.startswith(a + "/") for a in aliases if a):
            return None
        bases = (self.unit.directory, join(self.unit.directory, "src"))
        if not specifier.startswith("@") and any(
            self.tree.has_directory(join(b, name)) or self.tree.has(join(b, f"{name}{s}"))
            for b in bases
            for s in (".ts", ".js", ".tsx")
        ):
            return None
        return name

    def _declared_names(self, *scopes: Scope) -> set[str]:
        return self.declared.names(*scopes)

    def _providers(self, module: str) -> set[str]:
        """Package names that could satisfy an import, normalised."""
        if not self.python:
            return {module, f"@types/{module.lstrip('@').replace('/', '__')}"}
        probe = self.facts.room.probe if self.facts.room else None
        owners = {normalise(o) for o in probe.owners.get(module, [])} if probe else set()
        return owners | {normalise(guess_package(module)[0]), normalise(module)}

    def _is_declared(self, module: str, *scopes: Scope) -> bool:
        names = self._declared_names(*scopes)
        if self._providers(module) & names or self.declared.project_name in self._providers(module):
            return True
        # Families such as opencv-python-headless or psycopg2 share a module with their sibling.
        guess = normalise(guess_package(module)[0])
        return self.python and any(n.startswith(f"{guess}-") or guess == f"{n}-binary" for n in names)

    def _missing(self) -> dict[str, list[ImportUse]]:
        """Undeclared modules that the clean room cannot resolve. Empty without a clean room."""
        room = self.facts.room
        if room is None or room.probe is None or not room.probe.version:
            return {}
        found: dict[str, list[ImportUse]] = {}
        for name, uses in self._external().items():
            needed = [u for u in self._needed(uses) if u.file not in self._optional_files]
            if needed and not room.probe.resolves.get(name) and not self._is_declared(name):
                found[name] = needed
        for name in self._named_in_output():
            found.setdefault(name, [])
        return found

    def _named_in_output(self) -> set[str]:
        """Modules that failing commands said were missing."""
        room = self.facts.room
        if room is None or not (room.tested is False or room.built is False):
            return set()
        output, names = self._room_output(), set()
        if self.python:
            for name in _PY_MISSING.findall(output):
                use = ImportUse(name, join(self.unit.directory, "_"), 0, Area.TESTS, Need.REQUIRED)
                uses = [u for u in self.facts.static.imports if u.module.split(".")[0] == name]
                coped = bool(uses) and all(u.need is Need.GUARDED for u in uses)
                if not coped and self._python_external(use) and not self._is_declared(name):
                    names.add(name)
        else:
            for specifier in _JS_MISSING.findall(output):
                use = ImportUse(specifier, "", 0, Area.TESTS, Need.REQUIRED)
                if (name := self._node_external(use)) and not self._is_declared(name):
                    names.add(name)
            for program in self._programs_in(output):
                package = NODE_PROGRAMS.get(program)
                if package and not self._is_declared(package):
                    names.add(package)
        return names

    def _programs_in(self, output: str) -> set[str]:
        tried = {e.name for e in self._events("exec")} | set(TOOL_TO_DEBIAN) | set(NODE_PROGRAMS)
        found = set()
        for match in _COMMAND_MISSING.finditer(output):
            name = next(g for g in match.groups() if g)
            if match[2] and name not in tried:
                continue  # errno 2 also means that an ordinary file is missing
            found.add(name)
        return found

    # Declarations

    def _manifests(self) -> None:
        declared, external = self.declared, self._external()
        if self.python and not declared.manifests:
            needed = sorted(n for n, uses in external.items() if any(u.area is Area.SOURCE for u in uses))
            if needed:
                self._add(
                    Code.MISSING_MANIFEST,
                    self.unit.directory,
                    "No dependency manifest",
                    Severity.ERROR,
                    Confidence.CONFIRMED,
                    [Evidence(layer=Layer.STATIC, detail=f"The code imports {', '.join(needed[:8])}")],
                    Fix(
                        summary="Add a requirements.txt or pyproject.toml.",
                        file="requirements.txt",
                        snippet="\n".join(guess_package(n)[0] for n in needed),
                    ),
                )
        if isinstance(declared, NodeDeclared):
            self._node_lock(declared)
        if declared.manifests and declared.runtime_constraint is None:
            python = self.python
            self._add(
                Code.RUNTIME_VERSION_UNDECLARED,
                "python" if python else "node",
                f"The {'Python' if python else 'Node'} version is not declared",
                Severity.INFO,
                Confidence.CONFIRMED,
                [Evidence(layer=Layer.DECLARED, detail=f"Checked with {self.facts.plan.image}")],
                Fix(
                    summary="State the version you support.",
                    file="pyproject.toml" if python else "package.json",
                    snippet='requires-python = ">=3.12"' if python else '"engines": { "node": ">=22" }',
                ),
            )
        for path in committed_env_files(self.tree):
            if self._owns(path):
                self._add(
                    Code.ENV_FILE_COMMITTED,
                    path,
                    f"{path} is committed and assigns values",
                    Severity.WARNING,
                    Confidence.CONFIRMED,
                    [Evidence(layer=Layer.DECLARED, detail="Values are not shown here", file=path)],
                    Fix(summary="If any value is secret, rotate it. Commit a template such as .env.example instead."),
                )

    def _node_lock(self, declared: NodeDeclared) -> None:
        if declared.lock_mismatch:
            names = ", ".join(sorted(set(declared.lock_mismatch))[:6])
            self._add(
                Code.LOCKFILE_OUT_OF_SYNC,
                "package-lock.json",
                "package-lock.json does not match package.json",
                Severity.ERROR,
                Confidence.CONFIRMED,
                [Evidence(layer=Layer.DECLARED, detail=f"Differs for: {names}", file=declared.lockfiles[0])],
                Fix(summary="Regenerate and commit the lockfile.", snippet="npm install --package-lock-only"),
            )
        elif declared.dependencies and not declared.lockfiles:
            self._add(
                Code.LOCKFILE_MISSING,
                "package.json",
                "No lockfile, so installs change over time",
                Severity.INFO if declared.library else Severity.WARNING,
                Confidence.CONFIRMED,
                [Evidence(layer=Layer.DECLARED, detail=f"{len(declared.dependencies)} dependencies, none locked")],
                Fix(summary="Commit a lockfile.", snippet="npm install --package-lock-only"),
            )

    # Dependencies

    def _dependencies(self) -> None:
        missing = self._missing()
        room = self.facts.room
        probed = bool(room and room.probe and room.probe.version)
        for name, uses in self._external().items():
            needed = self._needed(uses)
            if probed:
                needed = [u for u in needed if u.file not in self._optional_files]
            if name in missing or not needed or (room and room.installed is False and not probed):
                continue
            if not self._is_declared(name):
                self._undeclared(name, needed, probed)
            elif not self._is_declared(name, Scope.RUNTIME, Scope.OPTIONAL) and self._has_runtime_scope():
                main = [u for u in needed if u.area is Area.SOURCE and u.need is Need.REQUIRED]
                if main and not (self._pytest_plugin and name in ("pytest", "_pytest")):
                    self._add(
                        Code.DEV_DEPENDENCY_IN_RUNTIME,
                        name,
                        f"{name} is imported by runtime code but declared only for development",
                        Severity.WARNING,
                        Confidence.LIKELY,
                        self._uses(main),
                        Fix(summary=f"Move {name} to the runtime dependencies."),
                    )
        for name, uses in missing.items():
            self._report_missing(name, uses)

    @staticmethod
    def _needed(uses: list[ImportUse]) -> list[ImportUse]:
        return [u for u in uses if u.need is not Need.GUARDED and u.area is not Area.AUXILIARY]

    @cached_property
    def _pytest_plugin(self) -> bool:
        """Code that only pytest loads can rely on pytest."""
        return any("pytest11" in (self.tree.read(path) or "") for path in self.declared.manifests)

    @cached_property
    def _optional_files(self) -> set[str]:
        """Files that load only with an extra that was not installed, such as one of several backends."""
        probe = self.facts.room.probe if self.facts.room else None
        return {
            use.file
            for name, uses in self._external().items()
            if probe
            and not probe.resolves.get(name)
            and self._is_declared(name, Scope.OPTIONAL)
            and not self._is_declared(name, Scope.RUNTIME)
            for use in uses
            if use.need is Need.REQUIRED
        }

    def _has_runtime_scope(self) -> bool:
        return bool(self._declared_names(Scope.RUNTIME))

    def _undeclared(self, name: str, needed: list[ImportUse], probed: bool) -> None:
        main = [u for u in needed if u.area is Area.SOURCE and u.need is Need.REQUIRED]
        if probed:
            probe = self.facts.room.probe if self.facts.room else None
            owner = next(iter(probe.owners.get(name, [])), name) if probe else name
            version = probe.installed.get(owner) if probe else None
            self._add(
                Code.TRANSITIVE_DEPENDENCY,
                name,
                f"{name} works only because another package installs it",
                Severity.WARNING if main else Severity.INFO,
                Confidence.CONFIRMED,
                [
                    *self._uses(main or needed),
                    Evidence(layer=Layer.DECLARED, detail=f"{owner} is not declared"),
                    Evidence(
                        layer=Layer.CLEAN_ROOM, detail=f"{owner} {version or ''} was installed indirectly".strip()
                    ),
                ],
                self._dependency_fix(owner, version, FixStatus.RESOLVES, bool(main)),
            )
            return
        package, known = (name, True) if not self.python else guess_package(name)
        self._add(
            Code.MISSING_DEPENDENCY,
            name,
            f"{name} is imported but not declared",
            Severity.ERROR if main else Severity.WARNING,
            Confidence.LIKELY,
            [*self._uses(main or needed), Evidence(layer=Layer.DECLARED, detail=f"{package} is not declared")],
            self._dependency_fix(package, None, FixStatus.SUGGESTED, bool(main), guessed=not known),
        )

    def _report_missing(self, name: str, uses: list[ImportUse]) -> None:
        room = self.facts.room
        main = [u for u in uses if u.area is Area.SOURCE and u.need is Need.REQUIRED]
        named = name in self._named_in_output()
        repair = room.repairs.get(name) if room else None
        package, known = (name, True) if not self.python else guess_package(name)
        status = repair.status if repair else FixStatus.SUGGESTED
        evidence = [
            *self._uses(main or uses),
            Evidence(layer=Layer.DECLARED, detail=f"{package} is not declared"),
            Evidence(layer=Layer.CLEAN_ROOM, detail=f"{name} is absent after a clean install"),
        ]
        if named:
            evidence.append(Evidence(layer=Layer.CLEAN_ROOM, detail=f"A failing command reported {name} as missing"))
        if status is FixStatus.PROVEN:
            evidence.append(Evidence(layer=Layer.CLEAN_ROOM, detail="The tests pass once it is added"))
        resolved = status is not FixStatus.SUGGESTED
        fix = self._dependency_fix(
            repair.package if repair else package,
            repair.version if repair else None,
            status,
            bool(main),
            guessed=not (known or resolved),
        )
        severity = Severity.ERROR if main or named else Severity.WARNING
        title = f"{name} is needed but not declared"
        self._add(Code.MISSING_DEPENDENCY, name, title, severity, Confidence.CONFIRMED, evidence, fix)

    def _dependency_fix(
        self, package: str, version: str | None, status: FixStatus, runtime: bool, *, guessed: bool = False
    ) -> Fix:
        note = " The package name is a guess, so check it before installing." if guessed else ""
        if not self.python:
            flag = "" if runtime else " --save-dev"
            manifest = join(self.unit.directory, "package.json")
            snippet = f"npm install{flag} {package}" + (f"@^{version}" if version else "")
            return Fix(summary=f"Declare {package}.{note}", file=manifest, snippet=snippet, status=status)
        wanted = Scope.RUNTIME if runtime else Scope.DEV
        files = [d.file for d in self.declared.dependencies if d.scope is wanted] or self.declared.manifests
        file = files[0] if files else join(self.unit.directory, "requirements.txt")
        requirement = f"{package}>={version}" if version and re.match(r"\d[\w.]*$", version) else package
        snippet = f'"{requirement}"' if file.endswith((".toml", ".py")) else requirement
        return Fix(summary=f"Declare {package} in {file}.{note}", file=file, snippet=snippet, status=status)

    @staticmethod
    def _uses(uses: list[ImportUse]) -> list[Evidence]:
        return [
            Evidence(layer=Layer.STATIC, detail=f"Imports {u.module}", file=u.file, line=u.line)
            for u in uses[:MAX_EVIDENCE]
        ]

    def _unused(self) -> None:
        room = self.facts.room
        if not (room and room.probe and room.installed and room.tested):
            return
        provided: dict[str, set[str]] = defaultdict(set)
        for module, owners in room.probe.owners.items():
            for owner in owners:
                provided[normalise(owner)].add(module)
        imported = {u.module.split(".")[0] for u in self.facts.static.imports}
        imported |= {e.name.split(".")[0] for e in self._events("import")}
        text = " ".join(self.tree.read(p) or "" for p in self.declared.manifests if not p.endswith(".txt"))
        for dependency in self.declared.dependencies:
            modules = {m for m in provided.get(dependency.name, set()) if not m.startswith("_")}
            if dependency.scope is not Scope.RUNTIME or not modules or modules & imported:
                continue
            if any(re.search(rf"\b{re.escape(m)}\b", text.replace(dependency.name, "")) for m in modules):
                continue  # named in configuration, such as a plugin or a command
            self._add(
                Code.UNUSED_DEPENDENCY,
                dependency.name,
                f"{dependency.name} is declared but no import of it was found",
                Severity.INFO,
                Confidence.POSSIBLE,
                [Evidence(layer=Layer.DECLARED, detail="Declared for runtime", file=dependency.file)],
                Fix(summary="Remove it if nothing loads it indirectly, for example as a plugin."),
            )

    # Files and modules the repository does not contain

    def _local_modules(self) -> None:
        seen: set[str] = set()
        for use in self.facts.static.imports:
            if use.area is Area.AUXILIARY or use.need is Need.GUARDED:
                continue
            path = self._absent_python(use) if self.python else self._absent_node(use)
            if path is None or path in seen:
                continue
            seen.add(path)
            local = next((p for p in self._spellings(path) if self.tree.exists_only_locally(p)), None)
            evidence = Evidence(layer=Layer.STATIC, detail=f"Imports {use.module}", file=use.file, line=use.line)
            if local:
                self._missing_file(local, evidence)
            elif not self._generated(path):
                self._add(
                    Code.MISSING_FILE,
                    path,
                    f"{path} is imported but is not in the repository",
                    Severity.INFO,
                    Confidence.POSSIBLE,
                    [evidence],
                    Fix(summary="Commit it, or document the step that generates it."),
                )

    def _spellings(self, path: str) -> list[str]:
        if self.python:
            return [f"{path}.py", f"{path}/__init__.py"]
        suffixes = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json", "/index.ts", "/index.tsx", "/index.js")
        return [path + s for s in suffixes]

    def _generated(self, path: str) -> bool:
        imported = any(e.ok and e.name.replace(".", "/") in path for e in self._events("import"))
        return imported or bool(re.search(r"(_version|version|_pb2|_pb2_grpc|generated|\.gen)", path))

    def _absent_python(self, use: ImportUse) -> str | None:
        if use.module.startswith("."):
            path = use.module[1:]
            return None if self._python_module(path) else path
        if use.module.split(".")[0] in sys.stdlib_module_names:
            return None
        located = self._locate(use)
        return join(located[0], use.module.replace(".", "/")) if located and not located[1] else None

    def _absent_node(self, use: ImportUse) -> str | None:
        specifier = use.module.split("?")[0]
        if not specifier.startswith(("./", "../")):
            return None
        parts = list(PurePosixPath(use.file).parent.parts)
        for part in PurePosixPath(specifier).parts:
            if part == "..":
                if not parts:
                    return None
                parts.pop()
            elif part != ".":
                parts.append(part)
        path = "/".join(parts)
        stem = re.sub(r"\.[cm]?jsx?$", "", path)  # TypeScript sources are imported with a .js suffix
        known = [*self._spellings(path), *self._spellings(stem)]
        known += [f"{stem}{s}" for s in (".mts", ".cts", ".d.ts", ".vue", ".svelte")]
        if not path or self.tree.has_directory(path) or any(self.tree.has(k) for k in known):
            return None
        return path

    def _missing_file(self, path: str, evidence: Evidence, severity: Severity = Severity.ERROR) -> None:
        if any(f.code is Code.MISSING_FILE and f.subject == path for f in self.findings):
            return
        self._add(
            Code.MISSING_FILE,
            path,
            f"{path} exists on this machine but is not committed",
            severity,
            Confidence.CONFIRMED,
            [evidence, Evidence(layer=Layer.CLEAN_ROOM, detail="A fresh clone does not contain it")],
            Fix(summary="Commit it, or document how to create it. Check .gitignore.", snippet=f"git add -f {path}"),
        )

    def _files(self) -> None:
        output = self._room_output()
        for event in dict.fromkeys(self._events("missing_file")):
            if event.name.startswith(".git/") or any(event.name.startswith(s) for s in self.tree.submodules):
                continue
            evidence = Evidence(layer=Layer.RUNTIME, detail=f"Opened {event.name}", file=event.file, line=event.line)
            harmful = self._tests_failed and bool(
                re.search(
                    rf"No such file or directory: ['\"][^'\"]*{re.escape(PurePosixPath(event.name).name)}['\"]", output
                )
            )
            if self.tree.exists_only_locally(event.name):
                self._missing_file(event.name, evidence, Severity.ERROR if harmful else Severity.INFO)
            elif harmful:
                self._add(
                    Code.MISSING_FILE,
                    event.name,
                    f"{event.name} is read but is not in the repository",
                    Severity.ERROR,
                    Confidence.LIKELY,
                    [evidence, Evidence(layer=Layer.CLEAN_ROOM, detail="A test failed because it is absent")],
                    Fix(summary="Commit it, or document the step that creates it."),
                )

    # Environment

    def _environment(self) -> None:
        known = documented(self.tree)
        uses = defaultdict(list)
        for use in self.facts.static.env:
            if use.area is Area.SOURCE and not is_standard(use.name):
                uses[use.name].append(use)
        absent = {e.name for e in self._events("env") if not e.ok}
        template = template_file(self.tree)
        output = self._room_output()
        for name, found in uses.items():
            if name in known or name in self.config.env:
                continue
            required = [u for u in found if u.required]
            broke = self._tests_failed and bool(re.search(rf"KeyError: '{re.escape(name)}'", output))
            severity = Severity.ERROR if broke else Severity.WARNING if required else Severity.INFO
            evidence = [
                Evidence(layer=Layer.STATIC, detail=f"Reads {name}", file=u.file, line=u.line)
                for u in (required or found)[:MAX_EVIDENCE]
            ]
            stated = f"{name} is missing from {template}" if template else "No env template or documentation names it"
            evidence.append(Evidence(layer=Layer.DECLARED, detail=stated))
            if name in absent:
                evidence.append(Evidence(layer=Layer.RUNTIME, detail="Read while it was not set"))
            if broke:
                evidence.append(Evidence(layer=Layer.CLEAN_ROOM, detail="A test failed because it is not set"))
            need = "required" if required else "optional"
            self._add(
                Code.UNDOCUMENTED_ENV_VAR,
                name,
                f"{name} is {need} but not documented",
                severity,
                Confidence.CONFIRMED if name in absent or broke else Confidence.LIKELY,
                evidence,
                Fix(
                    summary="Add it to your env template with a safe example value.",
                    file=template or ".env.example",
                    snippet=f"{name}=",
                ),
            )

    # System tools, paths and network

    def _tools(self) -> None:
        room = self.facts.room
        if room is None:
            return
        failed = room.installed is False or room.built is False or room.tested is False
        programs: dict[str, list[Evidence]] = defaultdict(list)
        for event in self._events("exec"):
            if not event.ok and "/" not in event.name:
                detail = f"Tried to run {event.name}"
                programs[event.name].append(
                    Evidence(layer=Layer.RUNTIME, detail=detail, file=event.file, line=event.line or None)
                )
        if failed:
            for name in self._programs_in(room.output("install", "build", "test")):
                programs[name].append(Evidence(layer=Layer.CLEAN_ROOM, detail=f"{name}: not found"))
        for name, evidence in programs.items():
            if not self.python and name in NODE_PROGRAMS:
                continue  # an npm package, reported as a dependency
            reported = any(e.layer is Layer.CLEAN_ROOM for e in evidence)
            package = TOOL_TO_DEBIAN.get(name)
            if not reported and package is None:
                continue  # an unknown program that did no harm is more likely a test double
            snippet = f'system_packages = ["{package}"]' if package else None
            evidence.append(Evidence(layer=Layer.DECLARED, detail=f"{name} is not in system_packages"))
            self._add(
                Code.MISSING_SYSTEM_TOOL,
                name,
                f"The program {name} is needed but not declared"
                if reported
                else f"The code runs {name}, which a clean machine lacks",
                Severity.ERROR if reported else Severity.INFO if room.tested else Severity.WARNING,
                Confidence.CONFIRMED if reported else Confidence.LIKELY,
                evidence,
                Fix(
                    summary="Document it in your setup instructions and declare it for ENVPROOF.",
                    file=".envproof.toml",
                    snippet=snippet,
                ),
            )

    def _paths(self) -> None:
        for use in self.facts.static.paths:
            self._add(
                Code.MACHINE_SPECIFIC_PATH,
                f"{use.file}:{use.line}",
                "A path from one person's machine is hard-coded",
                Severity.WARNING,
                Confidence.LIKELY,
                [Evidence(layer=Layer.STATIC, detail=use.value[:120], file=use.file, line=use.line)],
                Fix(summary="Use a path relative to the project, or read it from configuration."),
            )

    def _network(self) -> None:
        room = self.facts.room
        events = [e for e in (room.test_events if room else []) if e.kind == "network"]
        if not events or self.config.test_network:
            return
        hosts = sorted({e.name for e in events})
        self._add(
            Code.NETWORK_DURING_TESTS,
            ", ".join(hosts[:3]),
            "The tests try to reach the network",
            Severity.WARNING if self._tests_failed else Severity.INFO,
            Confidence.CONFIRMED,
            [
                Evidence(layer=Layer.RUNTIME, detail=f"Connects to {e.name}", file=e.file or None, line=e.line or None)
                for e in events[:MAX_EVIDENCE]
            ],
            Fix(
                summary="Stub the call, or allow network access during tests.",
                file=".envproof.toml",
                snippet="test_network = true",
            ),
        )

    # Phase outcomes

    def _phases(self) -> None:
        room = self.facts.room
        if room is None:
            return
        if room.installed is False:
            output = room.output("install")
            stale = re.search(
                r"package\.json and package-lock\.json|lockfile (needs to be updated|is not up to date|would have been)"
                r"|ERR_PNPM_OUTDATED_LOCKFILE|changed significantly since poetry\.lock",
                output,
            )
            if stale and not any(f.code is Code.LOCKFILE_OUT_OF_SYNC for f in self.findings):
                self._failure(Code.LOCKFILE_OUT_OF_SYNC, "lockfile", "The lockfile does not match the manifest", output)
            self._failure(Code.INSTALL_FAILED, "install", "The declared install failed on a clean machine", output)
        if room.built is False:
            self._failure(Code.BUILD_FAILED, "build", "The build failed on a clean machine", room.output("build"))
        if room.tested is False and not room.repaired_tests:
            self._failure(Code.TESTS_FAILED, "tests", "The tests failed on a clean machine", room.output("test"))

    def _failure(self, code: Code, subject: str, title: str, output: str) -> None:
        self._add(
            code,
            subject,
            title,
            Severity.ERROR,
            Confidence.CONFIRMED,
            [Evidence(layer=Layer.CLEAN_ROOM, detail=line) for line in error_lines(output)],
        )

    def _owns(self, path: str) -> bool:
        return self.unit.directory == "." or path.startswith(self.unit.directory + "/")


def error_lines(output: str, limit: int = 3) -> list[str]:
    """The lines most likely to explain a failure."""
    lines = [line.strip()[:300] for line in output.splitlines() if line.strip()]
    marker = re.compile(r"(E  +\S|ERROR\b|FAILED\b|error\b|Error:|npm (error|ERR!)|\w*(Error|Exception):)")
    strong = [line for line in lines if marker.match(line)]
    chosen = list(dict.fromkeys(strong))[:limit] or lines[-limit:]
    return chosen or ["The command produced no output"]


def _node_aliases(tree: SourceTree, directory: str) -> tuple[set[str], set[str]]:
    """Import prefixes from tsconfig, and the names of packages inside this repository."""
    aliases: set[str] = set()
    packages: set[str] = set()
    for path in tree.files:
        name = PurePosixPath(path).name
        if re.fullmatch(r"[tj]sconfig.*\.json", name) and len(PurePosixPath(path).parts) <= 4:
            text = tree.read(path) or ""
            block = re.search(r'"paths"\s*:\s*\{(.*?)\}', text, re.S)
            for key in re.findall(r'"([^"]+)"\s*:\s*\[', block[1] if block else ""):
                aliases.add(key.removesuffix("/*").removesuffix("*").rstrip("/"))
        elif re.match(r"(vite|vitest|webpack|next|jest|nuxt|astro|svelte)\.config\.", name):
            text = tree.read(path) or ""
            aliases.update(re.findall(r"['\"]([@~#][\w-]*|\^?@[\w-]+)['\"]\s*:\s*(?:path|resolve|file|['\"])", text))
        elif name == "package.json" and path != join(directory, "package.json"):
            try:
                data = json.loads(tree.read(path) or "{}")
            except (json.JSONDecodeError, RecursionError):
                continue
            if isinstance(data, dict) and isinstance(data.get("name"), str):
                packages.add(data["name"])
    return {a for a in aliases if a}, packages
