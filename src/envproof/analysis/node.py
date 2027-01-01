"""Static facts from JavaScript and TypeScript, using a small tokenizer.

A full parser would need a Node runtime on the host. Imports and ``process.env`` reads have a fixed shape, so tokens are
enough, provided that comments, strings, templates and regular expressions are recognised.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import partial

from envproof.analysis.base import Area, EnvUse, ImportUse, Need, PathUse, StaticFacts, area_of, personal_path
from envproof.source import SourceTree

SUFFIXES = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".mts", ".cts", ".tsx")
MAX_LINE = 20_000
_WORD = re.compile(r"[A-Za-z_$][\w$]*")
_NUMBER = re.compile(r"\d[\w.]*")
_REGEX = re.compile(r"/(?![*/])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
_BEFORE_REGEX = {
    "return",
    "typeof",
    "case",
    "in",
    "of",
    "delete",
    "void",
    "throw",
    "new",
    "else",
    "do",
    "await",
}


@dataclass(frozen=True)
class Token:
    kind: str  # word, string, punct, other
    text: str
    line: int


def tokenize(source: str) -> Iterator[Token]:
    position, line, length = 0, 1, len(source)
    previous: Token | None = None
    unclosed = {"'": 0, '"': 0}  # up to where a quote is known to have no partner, so a line is scanned once
    while position < length:
        char = source[position]
        if char == "\n":
            line += 1
            position += 1
            continue
        if char.isspace():
            position += 1
            continue
        if source.startswith("//", position):
            end = source.find("\n", position)
            position = length if end < 0 else end
            continue
        if source.startswith("/*", position):
            end = source.find("*/", position + 2)
            end = length if end < 0 else end + 2
            line += source.count("\n", position, end)
            position = end
            continue
        token: Token | None = None
        end = position + 1
        if char in "'\"":
            closing = _string_end(source, position) if position >= unclosed[char] else None
            if closing:
                end = closing
                token = Token("string", source[position + 1 : end - 1], line)
            else:
                end = position + 1  # an apostrophe in JSX text, not a string
                if position >= unclosed[char]:
                    newline = source.find("\n", position)
                    unclosed[char] = length if newline < 0 else newline
                token = Token("other", char, line)
        elif char == "`":
            end = _template_end(source, position)
            body = source[position + 1 : end - 1]
            if "${" in body:
                # Code inside ${} can read env vars or import, so its tokens count too.
                yield Token("other", "`", line)
                for expression, offset in _expressions(body):
                    for inner in tokenize(expression):
                        start = line + body.count("\n", 0, offset)
                        yield Token(inner.kind, inner.text, inner.line + start - 1)
                token = Token("other", "`", line)
            else:
                token = Token("string", body, line)
        elif match := _WORD.match(source, position):
            end, token = match.end(), Token("word", match[0], line)
        elif match := _NUMBER.match(source, position):
            end, token = match.end(), Token("other", match[0], line)
        elif char == "/" and _regex_allowed(previous) and (match := _REGEX.match(source, position)):
            end, token = match.end(), Token("other", "/", line)
        else:
            pair = source[position : position + 2]
            width = 2 if pair in ("||", "??", "?.", "=>", "&&", "==", "!=") else 1
            end, token = position + width, Token("punct", source[position : position + width], line)
        yield token
        previous = token
        line += source.count("\n", position, end)
        position = end


def _regex_allowed(previous: Token | None) -> bool:
    if previous is None:
        return True
    if previous.kind == "word":
        return previous.text in _BEFORE_REGEX
    return previous.kind == "punct" and previous.text not in (")", "]", "}")


def _string_end(source: str, start: int) -> int | None:
    position, quote = start + 1, source[start]
    while position < len(source):
        char = source[position]
        if char == "\\":
            position += 2
            continue
        if char == "\n":
            return None
        if char == quote:
            return position + 1
        position += 1
    return None


def _template_end(source: str, start: int) -> int:
    position, depth = start + 1, 0
    while position < len(source):
        char = source[position]
        if char == "\\":
            position += 2
            continue
        if source.startswith("${", position):
            depth += 1
            position += 2
            continue
        if char == "{" and depth:
            depth += 1
        elif char == "}" and depth:
            depth -= 1
        elif char == "`":
            if not depth:
                return position + 1
            position = _template_end(source, position)
            continue
        position += 1
    return len(source)


def _expressions(body: str) -> Iterator[tuple[str, int]]:
    position = 0
    while (start := body.find("${", position)) >= 0:
        depth, end = 1, start + 2
        while end < len(body) and depth:
            depth += {"{": 1, "}": -1}.get(body[end], 0)
            end += 1
        yield body[start + 2 : end - 1], start
        position = end


def script_blocks(path: str, source: str) -> str:
    """Return the script of a Vue or Svelte component, keeping line numbers."""
    if not path.endswith((".vue", ".svelte")):
        return source
    output, last = [], 0
    while (tag := source.find("<script", last)) >= 0:
        start = source.find(">", tag) + 1
        end = source.find("</script>", start)
        if not start or end < 0:
            break
        output.append("\n" * source.count("\n", last, start) + source[start:end])
        last = end
    return "".join(output)


def analyse(tree: SourceTree, directory: str, excluded: frozenset[str] = frozenset()) -> StaticFacts:
    facts = StaticFacts()
    for path in tree.under(directory):
        if not path.endswith((*SUFFIXES, ".vue", ".svelte")) or path.endswith((".d.ts", ".min.js")):
            continue
        if any(path.startswith(f"{other}/") for other in excluded) or "/node_modules/" in f"/{path}":
            continue
        text = tree.read(path)
        if text is None:
            continue
        facts.files += 1
        if max(map(len, text.splitlines()), default=0) > MAX_LINE:
            continue  # generated code
        try:
            _scan(path, area_of(path, directory), list(tokenize(script_blocks(path, text))), facts)
        except RecursionError:
            facts.unparsed.append(path)
    return facts


def _scan(path: str, area: Area, tokens: list[Token], facts: StaticFacts) -> None:
    blocks: list[str] = []  # why each open brace was opened: try, function, other
    size = len(tokens)

    def text(index: int) -> str:
        return tokens[index].text if 0 <= index < size and tokens[index].kind != "string" else ""

    def string(index: int) -> str | None:
        return tokens[index].text if 0 <= index < size and tokens[index].kind == "string" else None

    def add(module: str, line: int, *, static: bool) -> None:
        need = Need.GUARDED if "try" in blocks else Need.LAZY if "function" in blocks and not static else Need.REQUIRED
        facts.imports.append(ImportUse(module, path, line, area, need))

    for index, token in enumerate(tokens):
        if token.kind == "string":
            if area is Area.SOURCE and personal_path(token.text):
                facts.paths.append(PathUse(token.text, path, token.line))
            continue
        if token.text == "{":
            before = text(index - 1)
            blocks.append("try" if before == "try" else "function" if before in (")", "=>") else "other")
        elif token.text == "}" and blocks:
            blocks.pop()
        elif token.kind != "word" or text(index - 1) in (".", "?."):
            continue
        elif token.text in ("require", "import") and text(index + 1) == "(":
            if (module := string(index + 2)) and text(index + 3) in (")", ","):
                add(module, token.line, static=False)
        elif token.text == "import":
            if module := string(index + 1):
                add(module, token.line, static=True)
            elif not (text(index + 1) == "type" and text(index + 2) not in ("from", ",")):
                _from_clause(tokens, index, partial(add, line=token.line, static=True))
        elif token.text == "export" and text(index + 1) in ("*", "{"):
            _from_clause(tokens, index, partial(add, line=token.line, static=True))
        elif token.text == "process" and text(index + 1) == ".":
            _env_read(tokens, index, path, area, facts)
    for index, token in enumerate(tokens):  # import.meta.env, where the word before "env" is a property
        if token.text == "import" and token.kind == "word" and text(index + 2) == "meta" and text(index + 4) == "env":
            _env_read(tokens, index + 2, path, area, facts)


def _from_clause(tokens: list[Token], start: int, found: Callable[[str], None]) -> None:
    for index in range(start + 1, min(start + 400, len(tokens) - 1)):
        token = tokens[index]
        if token.kind == "word" and token.text == "from" and tokens[index + 1].kind == "string":
            found(tokens[index + 1].text)
            return
        if token.kind == "string" or token.text in (";", "(", "="):
            return


def _env_read(tokens: list[Token], index: int, path: str, area: Area, facts: StaticFacts) -> None:
    """Match ``X.env.NAME`` and ``X.env["NAME"]`` starting at X."""

    def at(offset: int) -> Token | None:
        return tokens[index + offset] if index + offset < len(tokens) else None

    dot, env, access, name = at(1), at(2), at(3), at(4)
    if not (dot and env and access and name and dot.text == "." and env.text == "env"):
        return
    if access.text in (".", "?.") and name.kind == "word":
        after = at(5)
    elif access.text == "[" and name.kind == "string":
        after = at(6)
    else:
        return
    if after and after.kind == "punct" and after.text == "=":
        return  # an assignment
    # A comparison or a fallback means the code copes when it is unset.
    copes = {"||", "??", "==", "!=", "&&", "?", "?."}
    before = tokens[index - 1].text if index else ""
    tested = before in {"!", "==", "!=", "typeof", "&&"}
    required = not tested and not (after and after.text in copes)
    facts.env.append(EnvUse(name.text, path, name.line, area, required))
