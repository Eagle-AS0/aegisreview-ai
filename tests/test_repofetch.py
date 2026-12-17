"""Repository fetch — the serverless clone fallback (no git binary → dulwich).

URL-validation tests live in test_api.py; here we cover the fallback path
that Vercel deployments take: subprocess FileNotFoundError → _clone_dulwich,
symlink flattening, and .git removal before scanning.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from aegis import repofetch
from aegis.repofetch import clone


def _make_source_repo(tmp: Path) -> Path:
    src = tmp / "src"
    src.mkdir()
    subprocess.run(["git", "init", "-q", str(src)], check=True)
    (src / "hello.py").write_text("print('hi')\n")
    os.symlink("hello.py", src / "link.py")
    subprocess.run(["git", "-C", str(src), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(src), "-c", "user.email=t@t", "-c", "user.name=t",
         "commit", "-qm", "init"],
        check=True,
    )
    return src


def test_dulwich_clone_flattens_symlinks(tmp_path: Path) -> None:
    src = _make_source_repo(tmp_path)
    dest = tmp_path / "out"
    repofetch._clone_dulwich(f"file://{src}", dest)
    assert (dest / "hello.py").exists()
    link = dest / "link.py"
    assert link.exists() and not link.is_symlink()
    assert link.read_text() == "hello.py"


def test_clone_falls_back_when_git_missing(tmp_path: Path, monkeypatch) -> None:
    def boom(*_a, **_k):
        raise FileNotFoundError("git")

    monkeypatch.setattr(repofetch.subprocess, "run", boom)

    def fake_dulwich(_url: str, dest: Path) -> None:
        dest.mkdir(parents=True)
        (dest / "x.py").write_text("1\n")
        (dest / ".git").mkdir()

    monkeypatch.setattr(repofetch, "_clone_dulwich", fake_dulwich)
    info = clone("https://github.com/octocat/Hello-World", workdir=tmp_path / "wd")
    try:
        assert info.path.name == "repo"
        assert (info.path / "x.py").exists()
        assert not (info.path / ".git").exists()  # dropped before scanning
        assert info.host == "github.com"
    finally:
        repofetch.cleanup(info)


def test_clone_dulwich_failure_cleans_workdir(tmp_path: Path, monkeypatch) -> None:
    def boom(*_a, **_k):
        raise FileNotFoundError("git")

    monkeypatch.setattr(repofetch.subprocess, "run", boom)

    def bad_dulwich(_url: str, _dest: Path) -> None:
        raise repofetch.RepoError("Could not clone repository: nope")

    monkeypatch.setattr(repofetch, "_clone_dulwich", bad_dulwich)
    wd = tmp_path / "wd2"
    try:
        clone("https://github.com/octocat/Hello-World", workdir=wd)
    except repofetch.RepoError as exc:
        assert "nope" in str(exc)
    else:
        raise AssertionError("expected RepoError")
    assert not wd.exists()  # cleaned up on failure
