"""A snapshot of what a fresh clone would contain.

The tree is untrusted. Nothing here executes repository code, and no symlink is followed out of the root.
"""

from __future__ import annotations

import io
import os
import subprocess
import tarfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path, PurePosixPath, PureWindowsPath

from envproof.errors import SourceError

MAX_FILES = 50_000
MAX_TOTAL_BYTES = 500 * 1024 * 1024
TIMESTAMP = 1_577_836_800  # 2020. The same for every file, and late enough for ZIP, which starts in 1980.
MAX_ANALYSED_BYTES = 1024 * 1024
MAX_ANALYSED_TOTAL = 100 * 1024 * 1024  # git stores identical files once, so a small push can expand enormously
SKIPPED_DIRECTORIES = frozenset(
    {
        ".git", ".hg", ".venv", "venv", "env", "node_modules", "__pycache__", ".tox", ".nox", ".mypy_cache",
        ".pytest_cache", ".ruff_cache", "dist", "build", ".next", ".eggs",
    }
)  # fmt: skip


@dataclass(frozen=True)
class SourceFile:
    path: str  # POSIX, relative to the root
    executable: bool = False
    symlink: bool = False
    normalise_newlines: bool = False


@dataclass
class SourceTree:
    root: Path
    files: dict[str, SourceFile]
    commit: str | None = None
    from_git: bool = False
    notes: list[str] = field(default_factory=list)
    submodules: list[str] = field(default_factory=list)
    _text: dict[str, str | None] = field(default_factory=dict, repr=False)
    _analysed: int = field(default=0, repr=False)
    _local: dict[str, bool] = field(default_factory=dict, repr=False)

    def has(self, path: str) -> bool:
        return path in self.files

    def has_directory(self, path: str) -> bool:
        return path.rstrip("/") in self._directories

    @cached_property
    def _directories(self) -> dict[str, list[str]]:
        """Every directory with the files at any depth below it."""
        found: dict[str, list[str]] = {}
        for name in self.files:
            end = name.rfind("/")
            while end > 0:
                found.setdefault(name[:end], []).append(name)
                end = name.rfind("/", 0, end)
        return found

    @cached_property
    def _real_root(self) -> Path:
        return self.root.resolve()

    def read(self, path: str) -> str | None:
        """Text of a file in the snapshot, or None when it is absent, binary, too large or unsafe."""
        if path not in self._text:
            self._text[path] = self._read(path)
        return self._text[path]

    def _read(self, path: str) -> str | None:
        entry = self.files.get(path)
        if entry is None or entry.symlink:
            return None
        target = self._safe(path)
        size = target.stat().st_size if target else 0
        if target is None or size > MAX_ANALYSED_BYTES:
            return None
        if self._analysed + size > MAX_ANALYSED_TOTAL:
            note = f"Only the first {MAX_ANALYSED_TOTAL // 2**20} MB of text were analysed."
            self.notes += [] if note in self.notes else [note]
            return None
        self._analysed += size
        data = target.read_bytes()
        if b"\0" in data[:8192]:
            return None
        return data.decode("utf-8-sig", errors="replace")

    def _safe(self, path: str) -> Path | None:
        """Resolve a path, refusing anything that ends up outside the root."""
        target = self.root / path
        try:
            resolved = target.resolve(strict=True)
        except (OSError, RuntimeError):
            return None
        return target if resolved.is_relative_to(self._real_root) and resolved.is_file() else None

    def exists_only_locally(self, path: str) -> bool:
        """True when the author's machine has a file that a fresh clone would not."""
        if path not in self._local:
            self._local[path] = self._exists_only_locally(path)
        return self._local[path]

    def _exists_only_locally(self, path: str) -> bool:
        # The path can come from the code under test, which must not learn about files outside the repository.
        outside = PurePosixPath(path).is_absolute() or PureWindowsPath(path).drive or ".." in PurePosixPath(path).parts
        if outside or "\0" in path or path in self.files or self.has_directory(path):
            return False
        try:
            return (self.root / path).resolve(strict=True).is_relative_to(self._real_root)
        except (OSError, RuntimeError, ValueError):
            return False

    def under(self, directory: str) -> Iterator[str]:
        if directory in ("", "."):
            yield from self.files
            return
        yield from self._directories.get(directory.rstrip("/"), ())

    def tar(self, prefix: str, uid: int, directories: Iterable[str] = ()) -> bytes:
        """The snapshot as a tar archive owned by the sandbox user."""
        buffer = io.BytesIO()
        total = 0
        made: set[str] = set()
        with tarfile.open(fileobj=buffer, mode="w") as archive:

            def make_directory(name: str) -> None:
                parts = PurePosixPath(name).parts
                for depth in range(1, len(parts) + 1):
                    current = "/".join(parts[:depth])
                    if current in made:
                        continue
                    made.add(current)
                    info = tarfile.TarInfo(current)
                    info.mtime = TIMESTAMP
                    info.type, info.mode, info.uid, info.gid = tarfile.DIRTYPE, 0o755, uid, uid
                    archive.addfile(info)

            for directory in (prefix, *directories):
                make_directory(directory)
            for entry in self.files.values():
                name = f"{prefix}/{entry.path}"
                info = tarfile.TarInfo(name)
                info.uid = info.gid = uid
                info.mtime = TIMESTAMP
                if entry.symlink:
                    link = self._link_target(entry.path)
                    if link is None:
                        continue
                    make_directory(str(PurePosixPath(name).parent))
                    info.type, info.linkname = tarfile.SYMTYPE, link
                    archive.addfile(info)
                    continue
                target = self._safe(entry.path)
                if target is None:
                    continue
                size = target.stat().st_size
                total += size
                if total > MAX_TOTAL_BYTES:
                    raise SourceError(f"The repository is larger than {MAX_TOTAL_BYTES // 2**20} MB.")
                data = target.read_bytes()
                if entry.normalise_newlines:
                    data = data.replace(b"\r\n", b"\n")
                make_directory(str(PurePosixPath(name).parent))
                info.size, info.mode = len(data), 0o755 if entry.executable else 0o644
                archive.addfile(info, io.BytesIO(data))
        return buffer.getvalue()

    def _link_target(self, path: str) -> str | None:
        """A symlink's target when it stays inside the repository."""
        full = self.root / path
        try:
            # Windows checkouts without symlink support store the target as file content.
            link = os.readlink(full) if full.is_symlink() else full.read_text("utf-8").strip()
        except (OSError, UnicodeDecodeError):
            return None
        link = link.replace("\\", "/")
        if PurePosixPath(link).is_absolute() or ":" in link:
            return None
        depth = len(PurePosixPath(path).parts) - 1
        for part in PurePosixPath(link).parts:
            depth += -1 if part == ".." else 1
            if depth < 0:
                return None
        return link


def _git(root: Path, *args: str) -> bytes | None:
    # A hostile checkout can name programs in .git/config, so the settings that run them are disabled.
    command = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-C", str(root), *args]
    try:
        result = subprocess.run(command, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def snapshot(root: Path) -> SourceTree:
    """Describe what a fresh clone of ``root`` would contain."""
    if not root.is_dir():
        raise SourceError(f"{root} is not a directory.")
    tree = _from_git(root) or _from_walk(root)
    if len(tree.files) > MAX_FILES:
        raise SourceError(f"The repository has more than {MAX_FILES} files.")
    return tree


def _from_git(root: Path) -> SourceTree | None:
    listing = _git(root, "ls-files", "-s", "-z")
    if not listing:
        return None
    crlf: set[str] = set()
    for record in (_git(root, "ls-files", "--eol", "-z") or b"").split(b"\0"):
        attributes, _, name = record.partition(b"\t")
        if attributes.startswith(b"i/lf") and b"w/crlf" in attributes:
            crlf.add(name.decode("utf-8", "surrogateescape"))
    files: dict[str, SourceFile] = {}
    notes: list[str] = []
    submodules: list[str] = []
    for record in listing.split(b"\0"):
        if not record:
            continue
        meta, _, raw = record.partition(b"\t")
        mode, path = meta.split(b" ", 1)[0], raw.decode("utf-8", "surrogateescape")
        if mode == b"160000":
            notes.append(f"Submodule {path} was not fetched.")
            submodules.append(path)
            continue
        if not (root / path).is_symlink() and not (root / path).is_file():
            continue  # deleted in the working tree
        files[path] = SourceFile(path, mode == b"100755", mode == b"120000", path in crlf)
    commit = (_git(root, "rev-parse", "HEAD") or b"").decode().strip() or None
    # Plumbing that compares file times and does not run filters a hostile .git/config could name.
    edited = {
        name
        for args in (("diff-files",), ("diff-index", "--cached", "HEAD"))
        for name in (_git(root, args[0], "--name-only", "-z", *args[1:]) or b"").split(b"\0")
        if name
    }
    if edited and commit:
        notes.append(f"{len(edited)} file(s) may differ from commit {commit[:10]}; the files on disk were checked.")
        commit = None
    untracked = [
        name.decode("utf-8", "replace")
        for name in (_git(root, "ls-files", "-o", "--exclude-standard", "-z") or b"").split(b"\0")
        if name
    ]
    if untracked:
        shown = ", ".join(untracked[:5]) + (", ..." if len(untracked) > 5 else "")
        notes.append(f"{len(untracked)} untracked file(s) left out, as a clone would: {shown}")
    return SourceTree(root, files, commit, True, notes, submodules)


def _from_walk(root: Path) -> SourceTree:
    files: dict[str, SourceFile] = {}
    for directory, names, filenames in os.walk(root, followlinks=False):
        names[:] = sorted(n for n in names if n not in SKIPPED_DIRECTORIES)
        for name in sorted(filenames):
            full = Path(directory) / name
            path = full.relative_to(root).as_posix()
            files[path] = SourceFile(path, os.name != "nt" and os.access(full, os.X_OK), full.is_symlink())
            if len(files) > MAX_FILES:
                return SourceTree(root, files)
    return SourceTree(root, files, notes=["Not a git checkout, so files git would leave out may be included."])
