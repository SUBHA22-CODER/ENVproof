from __future__ import annotations

import io
import os
import subprocess
import tarfile

import pytest

from envproof import source
from envproof.errors import SourceError
from envproof.source import SourceFile, SourceTree, snapshot


def git(root, *args):
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "-C", str(root), *identity, *args], check=True, capture_output=True)


@pytest.fixture
def repo(write):
    root = write({"app.py": "x = 1\n", ".gitignore": "local.py\n", "local.py": "secret = 1\n"})
    git(root, "init", "-q")
    git(root, "add", "app.py", ".gitignore")
    git(root, "commit", "-q", "-m", "first")
    return root


def names(archive: bytes) -> dict[str, tarfile.TarInfo]:
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        return {m.name: m for m in tar.getmembers()}


def test_ignored_files_are_left_out(repo):
    tree = snapshot(repo)
    assert set(tree.files) == {"app.py", ".gitignore"}
    assert tree.from_git
    assert len(tree.commit) == 40
    assert tree.exists_only_locally("local.py")
    assert not tree.exists_only_locally("app.py")


def test_untracked_files_are_left_out_and_mentioned(repo):
    (repo / "new.py").write_text("")
    tree = snapshot(repo)
    assert "new.py" not in tree.files
    assert any("new.py" in note for note in tree.notes)


def test_uncommitted_edits_to_tracked_files_are_used(repo):
    (repo / "app.py").write_bytes(b"x = 2\n")
    assert snapshot(repo).read("app.py") == "x = 2\n"


def test_executable_bit_comes_from_git(repo):
    (repo / "run.sh").write_text("#!/bin/sh\n")
    git(repo, "add", "run.sh")
    git(repo, "update-index", "--chmod=+x", "run.sh")
    members = names(snapshot(repo).tar("envproof/work", 10001))
    assert members["envproof/work/run.sh"].mode == 0o755
    assert members["envproof/work/app.py"].mode == 0o644
    assert {m.uid for m in members.values()} == {10001}


def test_windows_newlines_are_undone_when_git_added_them(repo):
    git(repo, "config", "core.autocrlf", "true")
    (repo / "app.py").write_bytes(b"x = 1\r\n")
    archive = snapshot(repo).tar("w", 1)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        assert tar.extractfile("w/app.py").read() == b"x = 1\n"


def test_walk_skips_environments(make):
    tree = make({"a.py": "", "node_modules/x/index.js": "", ".venv/lib/y.py": "", "dist/z.js": ""})
    assert set(tree.files) == {"a.py"}
    assert not tree.from_git


@pytest.mark.parametrize("link", ["../outside.txt", "/etc/passwd", "a/../../outside.txt", "C:/Windows/win.ini"])
def test_symlinks_that_leave_the_repository_are_dropped(tmp_path, link):
    root = tmp_path / "repo"
    root.mkdir()
    (tmp_path / "outside.txt").write_text("private")
    # Git on Windows stores a link as a file holding its target. Both forms take the same path.
    (root / "link").write_text(link)
    tree = SourceTree(root, {"link": SourceFile("link", symlink=True)})
    assert "w/link" not in names(tree.tar("w", 1))
    assert tree.read("link") is None


def test_inner_symlink_is_kept(tmp_path):
    (tmp_path / "link").write_text("real.txt")
    tree = SourceTree(tmp_path, {"link": SourceFile("link", symlink=True)})
    assert names(tree.tar("w", 1))["w/link"].linkname == "real.txt"


@pytest.mark.skipif(os.name == "nt", reason="creating symlinks needs privileges on Windows")
def test_file_reached_through_a_linked_directory_is_not_read(tmp_path):
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "key.py").write_text("SECRET = 1")
    root = tmp_path / "repo"
    root.mkdir()
    (root / "pkg").symlink_to(tmp_path / "private")
    tree = SourceTree(root, {"pkg/key.py": SourceFile("pkg/key.py")})
    assert tree.read("pkg/key.py") is None
    assert "w/pkg/key.py" not in names(tree.tar("w", 1))


def test_archived_files_can_be_packed_into_a_wheel(repo):
    """Found by running pallets/itsdangerous: ZIP rejects dates before 1980, so building a wheel failed."""
    members = names(snapshot(repo).tar("envproof/work", 10001))
    assert all(m.mtime >= 315_532_800 for m in members.values())


def test_binary_and_large_files_are_not_analysed(write, monkeypatch):
    root = write({"big.py": "x" * 50})
    (root / "blob.py").write_bytes(b"\0\1\2")
    monkeypatch.setattr(source, "MAX_ANALYSED_BYTES", 10)
    tree = snapshot(root)
    assert tree.read("big.py") is None
    assert tree.read("blob.py") is None


def test_size_limits(write, monkeypatch):
    root = write({"a.txt": "x" * 100, "b.txt": "y"})
    monkeypatch.setattr(source, "MAX_TOTAL_BYTES", 50)
    with pytest.raises(SourceError, match="larger"):
        snapshot(root).tar("w", 1)
    monkeypatch.setattr(source, "MAX_FILES", 1)
    with pytest.raises(SourceError, match="more than 1 files"):
        snapshot(root)


def test_missing_directory(tmp_path):
    with pytest.raises(SourceError):
        snapshot(tmp_path / "nope")


def test_files_outside_the_repository_cannot_be_probed(write, tmp_path_factory):
    root = write({"a.py": ""})
    outside = tmp_path_factory.mktemp("outside") / "secret.pem"
    outside.write_text("x")
    tree = snapshot(root)
    (root / "local.txt").write_text("")
    assert tree.exists_only_locally("local.txt")
    for path in (
        str(outside),
        outside.as_posix(),
        f"../{outside.parent.name}/secret.pem",
        "C:/Windows/win.ini",
        "a\0b",
    ):
        assert not tree.exists_only_locally(path)


def test_analysed_text_is_bounded(write, monkeypatch):
    monkeypatch.setattr(source, "MAX_ANALYSED_TOTAL", 10)
    tree = snapshot(write({"a.py": "123456", "b.py": "123456"}))
    assert tree.read("a.py")
    assert tree.read("b.py") is None
    assert any("were analysed" in note for note in tree.notes)


def test_edited_checkout_is_not_attributed_to_its_commit(repo):
    (repo / "app.py").write_text("x = 1000\n")
    tree = snapshot(repo)
    assert tree.commit is None
    assert any("may differ from commit" in note for note in tree.notes)
