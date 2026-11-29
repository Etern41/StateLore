"""Shared fixtures for StateLore tests. All data is synthetic."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


def git(repo: Path, *args: str) -> str:
    """Run git in a test repository and return stdout."""
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def try_symlink(link: Path, target: Path) -> bool:
    """Create a symlink, or report that this host cannot.

    Windows without Developer Mode or an elevated process returns WinError 1314.
    The security assertion still runs on hosts that can create the link.
    """
    try:
        link.symlink_to(target)
    except OSError as exc:
        winerror = getattr(exc, "winerror", None)
        if winerror == 1314 or exc.errno in {1, 13}:
            return False
        raise
    return True


def init_repo(path: Path) -> Path:
    """Create a tiny Git repository with one commit and a local identity."""
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-b", "main")
    git(path, "config", "user.email", "dev@example.com")
    git(path, "config", "user.name", "Example Dev")
    (path / "README.md").write_text("# Example\n", encoding="utf-8")
    git(path, "add", "README.md")
    git(path, "commit", "-m", "initial")
    return path


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return init_repo(tmp_path / "repo")
