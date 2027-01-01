"""Static facts from Python source, using the standard library parser."""

from __future__ import annotations

import ast
import re
import warnings
from pathlib import PurePosixPath

from envproof.analysis.base import Area, EnvUse, ImportUse, Need, PathUse, StaticFacts, area_of, personal_path
from envproof.source import SourceTree

_TOLERATED = {"ImportError", "ModuleNotFoundError", "Exception", "BaseException"}


def analyse(tree: SourceTree, directory: str, excluded: frozenset[str] = frozenset()) -> StaticFacts:
    facts = StaticFacts()
    for path in tree.under(directory):
        if not path.endswith(".py") or any(path.startswith(f"{other}/") for other in excluded):
            continue
        text = tree.read(path)
        if text is None:
            continue
        facts.files += 1
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                module = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            facts.unparsed.append(path)
            continue
        # A script with its own dependency block (PEP 723) is not part of the project's environment.
        standalone = re.search(r"^# /// script\s*$", text, re.M)
        visitor = _Visitor(path, Area.AUXILIARY if standalone else area_of(path, directory), facts)
        try:
            visitor.visit(module)
        except RecursionError:
            facts.unparsed.append(path)
    return facts


class _Visitor(ast.NodeVisitor):
    def __init__(self, path: str, area: Area, facts: StaticFacts) -> None:
        self.path, self.area, self.facts = path, area, facts
        self.depth = 0  # functions and conditions
        self.guarded = 0
        self.skippable: set[str] = set()  # names passed to pytest.importorskip
        self.package = list(PurePosixPath(path).parts[:-1])

    # Imports

    def _import(self, name: str, line: int) -> None:
        skip = self.guarded or name.split(".", maxsplit=1)[0] in self.skippable
        need = Need.GUARDED if skip else Need.LAZY if self.depth else Need.REQUIRED
        self.facts.imports.append(ImportUse(name, self.path, line, self.area, need))

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self._import(alias.name, node.lineno)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level == 0 and node.module:
            self._import(node.module, node.lineno)
        elif node.level and node.module:
            # Keep relative imports as a path so missing local modules can be found.
            base = self.package[: len(self.package) - (node.level - 1)]
            self._import("." + "/".join([*base, *node.module.split(".")]), node.lineno)

    # Context

    def _nested(self, node: ast.AST) -> None:
        self.depth += 1
        self.generic_visit(node)
        self.depth -= 1

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._nested(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._nested(node)

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self._nested(node)

    def visit_If(self, node: ast.If) -> None:
        test = ast.unparse(node.test)
        self.visit(node.test)
        markers = (
            "TYPE_CHECKING",
            "version_info",
            "sys.platform",
            "os.name",
            "platform.",
            "find_spec",
            "HAS_",
        )
        if any(marker in test for marker in markers):
            self.guarded += 1
            self._each(node.body + node.orelse)
            self.guarded -= 1
            return
        main = "__name__" in test
        self.depth += 0 if main else 1
        self._each(node.body + node.orelse)
        self.depth -= 0 if main else 1

    def _each(self, nodes: list[ast.stmt]) -> None:
        for child in nodes:
            self.visit(child)

    def visit_Try(self, node: ast.Try) -> None:
        names = {n for h in node.handlers for n in _handled(h)}
        tolerated = bool(names & _TOLERATED)
        self.guarded += tolerated
        self._each(node.body)
        # A fallback import in the handler is an alternative, not a requirement.
        for handler in node.handlers:
            self._each(handler.body)
        self.guarded -= tolerated
        self._each(node.orelse + node.finalbody)

    def visit_With(self, node: ast.With) -> None:
        for item in node.items:
            self.visit(item)
        text = " ".join(ast.unparse(item.context_expr) for item in node.items)
        tolerated = ("suppress" in text and "ImportError" in text) or ("raises" in text and "Import" in text)
        self.guarded += tolerated
        self._each(node.body)
        self.guarded -= tolerated

    # Environment variables and paths

    def _env(self, node: ast.AST, name: str, required: bool) -> None:
        line = getattr(node, "lineno", 0)
        self.facts.env.append(EnvUse(name, self.path, line, self.area, required and not self.guarded))

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if isinstance(node.ctx, ast.Load) and _is_environ(node.value) and (name := _string(node.slice)):
            self._env(node, name, True)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        function = node.func
        name = _string(node.args[0]) if node.args else None
        if name and isinstance(function, ast.Attribute):
            getter = function.attr == "get" and _is_environ(function.value)
            if getter or (function.attr == "getenv" and _dotted(function.value) == "os"):
                self._env(node, name, False)
            elif function.attr == "importorskip":
                self.skippable.add(name.split(".")[0])
            elif function.attr == "import_module" and not name.startswith("."):
                self._import(name, node.lineno)
        elif name and isinstance(function, ast.Name):
            if function.id == "getenv":
                self._env(node, name, False)
            elif function.id == "importorskip":
                self.skippable.add(name.split(".")[0])
        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if any(_dotted(base).split(".")[-1] == "BaseSettings" for base in node.bases):
            self._settings(node)
        self.generic_visit(node)

    def _settings(self, node: ast.ClassDef) -> None:
        """A pydantic-settings field without a default is a required environment variable."""
        prefix = ""
        for child in ast.walk(node):
            if isinstance(child, ast.keyword) and child.arg == "env_prefix":
                prefix = _string(child.value) or ""
            if isinstance(child, ast.Assign) and any(_dotted(t) == "env_prefix" for t in child.targets):
                prefix = _string(child.value) or ""
        for field in node.body:
            if not (isinstance(field, ast.AnnAssign) and isinstance(field.target, ast.Name)):
                continue
            if field.target.id.startswith("_") or "ClassVar" in ast.unparse(field.annotation):
                continue
            if field.value is None:
                self._env(field, (prefix + field.target.id).upper(), True)

    def visit_Constant(self, node: ast.Constant) -> None:
        if self.area is Area.SOURCE and isinstance(node.value, str) and personal_path(node.value):
            self.facts.paths.append(PathUse(node.value, self.path, node.lineno))


def _handled(handler: ast.ExceptHandler) -> list[str]:
    if handler.type is None:
        return ["BaseException"]
    items = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return [_dotted(item).split(".")[-1] for item in items]


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_dotted(node.value)}.{node.attr}"
    if isinstance(node, ast.Subscript):
        return _dotted(node.value)
    return ""


def _is_environ(node: ast.AST) -> bool:
    return _dotted(node) in ("os.environ", "environ")


def _string(node: ast.AST) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None
