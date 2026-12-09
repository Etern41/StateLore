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
    items = _file_evidence(root, names)
    if items is None:
        return None
    # Guard staged/index changes or newly introduced paths during observation.
    if _tracked_changes(root) != status:
        return None
    material = json.dumps([state.head_sha, raw, items], ensure_ascii=True, separators=(",", ":"))
    return "sha256-v1:" + hashlib.sha256(material.encode("ascii")).hexdigest()



def _file_evidence(
    root: Path, names: set[str], *, object_format: str = "", blobs: dict[str, tuple[str, str]] | None = None,
) -> list[tuple[str, int, str]] | None:
    if len(names) > _MAX_FILES:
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
            if blobs is not None:
                # Git can normalize CRLF on add. Keep the raw worktree hash
                # regardless; allow only this alternative representation of the
                # same observed UTF-8 bytes, not arbitrary clean filters.
                normalized = data.replace(b"\r\n", b"\n")
                if b"\x00" in data or b"\r" in normalized:
                    normalized = data
                blobs[name] = (_git_blob(object_format, data), _git_blob(object_format, normalized))
            items.append((name, stat.S_IMODE(after.st_mode), hashlib.sha256(data).hexdigest()))
    except (OSError, StateLoreError, ValueError):
        return None
    return items


def _git_blob(object_format: str, data: bytes) -> str:
    obj = hashlib.new(object_format)
    obj.update(f"blob {len(data)}\0".encode("ascii"))
    obj.update(data)
    return obj.hexdigest()


def _index_proof(root: Path) -> dict[str, tuple[str, str]] | None:
    index = _run_git(root, ["ls-files", "--stage", "-z"])
    flags = _run_git(root, ["ls-files", "-v", "-z"])
    if (
        index is None or flags is None or index.returncode or flags.returncode
        or "\ufffd" in index.stdout + flags.stdout
        or not index.stdout.endswith("\0") or not flags.stdout.endswith("\0")
    ):
        return None
    entries: dict[str, tuple[str, str]] = {}
    for entry in index.stdout.split("\0")[:-1]:
        fields, separator, name = entry.partition("\t")
        parts = fields.split()
        if not separator or len(parts) != 3 or parts[2] != "0" or parts[0] not in {"100644", "100755"} or name in entries:
            return None
        entries[name] = (parts[0], parts[1])
    flag_entries = flags.stdout.split("\0")[:-1]
    if len(flag_entries) != len(entries) or set(flag_entries) != {"H " + name for name in entries}:
        return None
    return entries


def _commit_receipt(
    root: Path, named: list[str], changed: set[str], anchor: str, *, unstaged: set[str] | None = None,
) -> str | None:
    index = _index_proof(root)
    if index is None or not changed or not changed.union(named) <= index.keys():
        return None
    if unstaged:
        result = _run_git(root, ["rev-parse", "--show-object-format"])
        fmt = result.stdout.strip() if result is not None and not result.returncode else ""
        if fmt not in {"sha1", "sha256"}:
            return None
        blobs: dict[str, tuple[str, str]] = {}
        raw = _file_evidence(root, changed.union(named), object_format=fmt, blobs=blobs)
        if raw is None:
            return None
        candidates = [
            {**index, **{name: (index[name][0], blobs[name][representation]) for name in unstaged}}
            for representation in (0, 1)
        ]
    else:
        raw = _file_evidence(root, changed.union(named))
        candidates = [index]
    if raw is None or _index_proof(root) != index:
        return None
    proofs = []
    for candidate in candidates:
        proof = json.dumps([anchor, sorted(candidate.items()), raw], ensure_ascii=True, separators=(",", ":"))
        proofs.append(hashlib.sha256(proof.encode("ascii")).hexdigest())
    return "sha256-v1:" + ":".join(dict.fromkeys(proofs))


def staged_commit_seal(state: GitState, named: list[str]) -> str | None:
    root = state.repo_root
    if root is None or not state.head_sha or not state.branch or not state.dirty_known or state.identity_uncertain:
        return None
    observed = _tracked_changes(root)
    if not observed or not observed[1]:
        return None
    # For pure unstaged tracked edits predict the Git blob from the exact observed bytes.
    # No filters are invoked; retain at most the raw and LF-normalized blob candidates.
    unstaged = set()
    for entry in observed[0].split("\0")[:-1]:
        fields = entry.split(" ", 8)
        if entry.startswith("1 .M N... ") and fields[4] == fields[5] and fields[5] in {"100644", "100755"}:
            unstaged.add(fields[8])
        elif not entry.startswith(("1 M. N... ", "1 A. N... ")):
            return None
    seal = _commit_receipt(root, named, observed[1], state.head_sha, unstaged=unstaged)
    return seal if _tracked_changes(root) == observed else None


def verify_staged_commit(
    state: GitState, named: list[str], anchor: str | None, expected: str,
) -> bool:
    root = state.repo_root
    if root is None or not anchor or not state.head_sha or not state.dirty_known or state.identity_uncertain or state.dirty_count:
        return False
    parent = _run_git(root, ["rev-list", "--parents", "-n", "1", state.head_sha])
    if parent is None or parent.returncode or parent.stdout.split() != [state.head_sha, anchor]:
        return False
    changed = _run_git(root, ["diff-tree", "-r", "--no-commit-id", "--name-only", "--no-renames", "-z", anchor, state.head_sha])
    if changed is None or changed.returncode or "\ufffd" in changed.stdout or not changed.stdout.endswith("\0"):
        return False
    # Compare both the actual committed tree and the observed index; hidden index flags
    # are rejected before relying on a clean status.
    tree = _run_git(root, ["ls-tree", "-r", "-z", state.head_sha])
    index = _run_git(root, ["ls-files", "--stage", "-z"])
    if tree is None or index is None or tree.returncode or index.returncode or "\ufffd" in tree.stdout + index.stdout:
        return False
    tree_entries = set()
    for entry in tree.stdout.split("\0")[:-1]:
        meta, tab, name = entry.partition("\t")
        fields = meta.split()
        if not tab or len(fields) != 3 or fields[1] != "blob":
            return False
        tree_entries.add(f"{fields[0]} {fields[2]} 0\t{name}")
    if not tree.stdout.endswith("\0") or not index.stdout.endswith("\0") or tree_entries != set(index.stdout.split("\0")[:-1]):
        return False
    receipt = _commit_receipt(root, named, set(changed.stdout.split("\0")[:-1]), anchor)
    return receipt is not None and receipt[10:] in expected[10:].split(":") and _tracked_changes(root) == ("", set())
