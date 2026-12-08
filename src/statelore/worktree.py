"""Bounded local evidence for resuming unchanged, uncommitted text work."""
from __future__ import annotations

import hashlib
import json
import stat
from pathlib import Path, PurePosixPath

from statelore.errors import StateLoreError
from statelore.git_info import GitState, _run_git
from statelore.safe_fs import safe_read_text

_MAX_FILES = 64
_MAX_BYTES = 2 * 1024 * 1024
_STATUS = ("status", "--porcelain=v2", "-z", "--untracked-files=all", "--no-renames", "--ignore-submodules=none")
_FILE_MODES = {"000000", "100644", "100755"}


def _tracked_changes(root: Path) -> tuple[str, set[str]] | None:
    result = _run_git(root, list(_STATUS))
    if result is None or result.returncode or "\ufffd" in result.stdout:
        return None
    content = result.stdout
    if content and not content.endswith("\0"):
        return None
    names = set()
    for entry in content.split("\0")[:-1]:
        if entry.startswith("? "):
            name = entry[2:]
        elif entry.startswith("1 "):
            fields = entry.split(" ", 8)
            # Do not silently flatten submodules, links, conflicts, or unusual modes.
            if len(fields) != 9 or fields[2] != "N..." or not set(fields[3:6]) <= _FILE_MODES:
                return None
            name = fields[8]
        else:
            return None
        if not name or name.endswith("/") or name in names:
            return None
        names.add(name)
        if len(names) > _MAX_FILES:
            return None
    return content, names


def worktree_digest(state: GitState, paths: list[str]) -> str | None:
    """Hash Git-visible changes and explicitly named local UTF-8 evidence, or abstain."""
    root = state.repo_root
    if root is None or state.head_sha is None or not state.dirty_known or state.identity_uncertain:
        return None
    status = _tracked_changes(root)
    if status is None:
        return None
    raw, changed = status
    names = changed | set(paths)
    if len(names) > _MAX_FILES or not names:
        return None
    remaining = _MAX_BYTES
    items: list[tuple[str, int, str]] = []
    try:
        for name in sorted(names):
            # Reject absolute and non-canonical paths including NTFS streams and .git aliases.
            parts = name.split("/")
            posix = PurePosixPath(name)
            if (
                any(part in {"", ".", ".."} or part.rstrip(" .").casefold() == ".git" for part in parts)
                or "\\" in name or ":" in name or posix.is_absolute()
                or any(ord(char) < 32 for char in name)
            ):
                return None
            path = root / name
            before = path.lstat()
            data = safe_read_text(root, path, max_bytes=remaining, canonical_root=True).encode("utf-8")
            after = path.lstat()
            if (
                before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_mode
            ) != (
                after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_mode
            ):
                return None
            remaining -= len(data)
            items.append((name, stat.S_IMODE(after.st_mode), hashlib.sha256(data).hexdigest()))
    except (OSError, StateLoreError, ValueError):
        return None
    # Guard staged/index changes or newly introduced paths during observation.
    if _tracked_changes(root) != status:
        return None
    material = json.dumps([state.head_sha, raw, items], ensure_ascii=True, separators=(",", ":"))
    return "sha256-v1:" + hashlib.sha256(material.encode("ascii")).hexdigest()
