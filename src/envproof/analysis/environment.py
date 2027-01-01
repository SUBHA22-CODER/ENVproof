"""Which environment variables a repository documents, and which need no documentation."""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from envproof.source import SourceTree

_NAME = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b")
_TEMPLATE = re.compile(r"^\.?env[._-](example|sample|template|dist|defaults?|test|ci)$|^(example|sample)\.env$", re.I)
_DOCUMENTS = re.compile(
    r"(\.(md|rst|adoc)$)|(^docker-compose.*\.ya?ml$)|(^compose.*\.ya?ml$)|(^Dockerfile)|(^app\.json$)"
    r"|(^(render|fly|railway|vercel|netlify)\.(ya?ml|toml|json)$)|(^action\.ya?ml$)",
    re.I,
)
_STANDARD = re.compile(
    r"^(PATH|HOME|USER|USERNAME|USERPROFILE|SHELL|TERM|LANG|LC_\w+|TZ|PWD|TMP|TEMP|TMPDIR|EDITOR|PAGER|DISPLAY|COLUMNS"
    r"|LINES|HOSTNAME|LOGNAME|APPDATA|LOCALAPPDATA|PROGRAMDATA|PROGRAMFILES|SYSTEMROOT|COMSPEC|PATHEXT|XDG_\w+|CI"
    r"|NO_COLOR|FORCE_COLOR|CLICOLOR\w*|DEBUG|NODE_ENV|NODE_OPTIONS|BABEL_ENV|JEST_WORKER_ID|VITEST\w*|npm_\w+|INIT_CWD"
    r"|PYTHON[A-Z]+|PYTEST_\w+|VIRTUAL_ENV|CONDA_\w+|COVERAGE_\w+|TOX_\w+|GITHUB_\w+|RUNNER_\w+|GITLAB_\w+|TRAVIS\w*"
    r"|HTTPS?_PROXY|NO_PROXY|https?_proxy|no_proxy|ALL_PROXY|MODE|DEV|PROD|SSR|BASE_URL|WINDIR|OS|SSH_\w+|DOCKER_HOST)$"
)


def is_standard(name: str) -> bool:
    return bool(_STANDARD.match(name))


def documented(tree: SourceTree) -> dict[str, str]:
    """Map each name mentioned in a template, document or deployment file to that file."""
    names: dict[str, str] = {}
    for path in tree.files:
        name = PurePosixPath(path).name
        workflow = path.startswith(".github/workflows/")
        if not (_TEMPLATE.match(name) or _DOCUMENTS.search(name) or workflow):
            continue
        for match in _NAME.finditer(tree.read(path) or ""):
            names.setdefault(match[0], path)
    return names


def template_file(tree: SourceTree) -> str | None:
    return next((p for p in sorted(tree.files, key=len) if _TEMPLATE.match(PurePosixPath(p).name)), None)


def committed_env_files(tree: SourceTree) -> list[str]:
    """Real env files in the repository that assign at least one value."""
    found = []
    for path in tree.files:
        if re.fullmatch(r"\.env(\.(local|production|prod|staging))?", PurePosixPath(path).name):
            text = tree.read(path) or ""
            if re.search(r"^\s*(export\s+)?\w+\s*=\s*\S", text, re.M):
                found.append(path)
    return found
