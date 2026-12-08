"""Optional Git repository inspection and provenance verification.

StateLore works with or without Git. When Git is unavailable or the workspace
is not a Git repository, functions degrade cleanly to ``non_git`` / ``git_unavailable``.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from statelore.errors import SecurityError

_GIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
_MAX_METADATA_BYTES = 128 * 1024
_MAX_STATUS_BYTES = 8 * 1024 * 1024


def validate_git_sha(value: str | None) -> str | None:
    """Accept only hex commit SHAs so recorded metadata cannot smuggle git flags."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _GIT_SHA_RE.fullmatch(cleaned):
        raise SecurityError(f"Invalid git SHA (expected 7-64 hex chars): {value!r}")
    return cleaned.lower()


@dataclass(frozen=True)
class GitState:
    """Point-in-time Git metadata for a workspace."""

    available: bool
    is_repo: bool
    repo_root: Path | None = None
    git_common_dir: Path | None = None
    branch: str | None = None
    head_sha: str | None = None
    dirty_count: int = 0
    is_detached: bool = False
    identity_uncertain: bool = False
    dirty_known: bool = True
    head_known: bool = True


@dataclass(frozen=True)
class AncestorCheck:
    """Result of comparing a recorded commit SHA against current HEAD."""

    status: str  # exact | ahead | diverged | missing_commit | non_git | git_unavailable | no_recorded_sha
    commits_ahead: int | None = None
    detail: str = ""


def _run_git(cwd: Path, args: list[str], *, timeout: float = 5.0) -> subprocess.CompletedProcess[str] | None:
    if timeout <= 0:
        return None
    executable = shutil.which("git")
    if executable is None or not Path(executable).is_absolute() or Path(executable).is_relative_to(cwd):
        return None
    argv = [executable, "--no-optional-locks", "-c", "core.fsmonitor=false", *args]
    stdout_cap = _MAX_STATUS_BYTES if args and args[0] == "status" else _MAX_METADATA_BYTES
    deadline = time.monotonic() + timeout
    try:
        process = subprocess.Popen(
            argv, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env={**os.environ, "LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0"},
        )
    except OSError:
        return None
    output: dict[str, bytes] = {}

    def capture(label: str, pipe: IO[bytes], limit: int) -> None:
        with pipe, suppress(OSError):
            output[label] = pipe.read(limit + 1)

    readers = []
    for label, pipe, limit in (("stdout", process.stdout, stdout_cap), ("stderr", process.stderr, _MAX_METADATA_BYTES)):
        if pipe is not None:
            reader = threading.Thread(target=capture, args=(label, pipe, limit), daemon=True)
            readers.append(reader)
            reader.start()
    try:
        code = process.wait(timeout=max(0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        with suppress(OSError, subprocess.TimeoutExpired):
            process.kill()
            process.wait(timeout=0.2)
        return None
    for reader in readers:
        reader.join(timeout=max(0, deadline - time.monotonic()))
    stdout = output.get("stdout")
    stderr = output.get("stderr")
    if stdout is None or stderr is None or len(stdout) > stdout_cap or len(stderr) > _MAX_METADATA_BYTES:
        return None
    return subprocess.CompletedProcess(argv, code, stdout.decode("utf-8", errors="replace"), stderr.decode("utf-8", errors="replace"))


def inspect_git(workspace: Path, *, identity_only: bool = False, include_dirty: bool = True, timeout: float = 5.0) -> GitState:
    """Inspect optional Git state for ``workspace``."""
    resolved = workspace.resolve()
    if shutil.which("git") is None:
        # A plain folder can still recover. A Git marker or override requires a
        # verified identity before the CLI can choose its memory scope.
        uncertain = any(name in os.environ for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"))
        if not uncertain:
            for directory in (resolved, *resolved.parents):
                try:
                    (directory / ".git").lstat()
                except FileNotFoundError:
                    continue
                except OSError:
                    pass
                uncertain = True
                break
        return GitState(available=False, is_repo=False, identity_uncertain=uncertain)

    deadline = time.monotonic() + timeout

    def run(directory: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
        return _run_git(directory, list(args), timeout=deadline - time.monotonic())

    top = run(resolved, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-common-dir")
    if top is None:
        return GitState(available=False, is_repo=False, identity_uncertain=True)
    if top.returncode != 0:
        return GitState(available=True, is_repo=False, identity_uncertain="not a git repository" not in top.stderr.lower())

    paths = top.stdout.splitlines()
    if len(paths) == 2 and all(Path(path).is_absolute() for path in paths):
        repo_root, common_dir = (Path(path).resolve() for path in paths)
    else:
        # Older Git echoes the unsupported --path-format argument.
        root = run(resolved, "rev-parse", "--show-toplevel")
        if root is None or root.returncode != 0 or not root.stdout.strip():
            return GitState(available=False, is_repo=False, identity_uncertain=True)
        repo_root = Path(root.stdout.strip()).resolve()
        common = run(repo_root, "rev-parse", "--git-common-dir")
        if common is None or common.returncode != 0 or not common.stdout.strip():
            return GitState(available=False, is_repo=True, repo_root=repo_root, identity_uncertain=True)
        common_dir = (repo_root / common.stdout.strip()).resolve()

    sym = run(repo_root, "symbolic-ref", "--quiet", "--short", "HEAD")
    branch = sym.stdout.strip() if sym and sym.returncode == 0 else None
    if identity_only and branch:
        return GitState(available=True, is_repo=True, repo_root=repo_root, git_common_dir=common_dir, branch=branch, dirty_known=False, head_known=False)

    head_sha: str | None = None
    head_res = run(repo_root, "rev-parse", "--verify", "HEAD")
    if head_res is not None and head_res.returncode == 0 and head_res.stdout.strip():
        head_sha = head_res.stdout.strip()

    is_detached = branch is None and head_sha is not None and sym is not None and sym.returncode == 1
    if is_detached and head_sha is not None:
        branch = f"detached@{head_sha[:10]}"

    dirty_count = 0
    dirty_known = False
    if not identity_only and include_dirty:
        status_res = run(repo_root, "status", "--porcelain=v1", "--untracked-files=normal")
        if status_res is not None and status_res.returncode == 0:
            dirty_count = sum(1 for line in status_res.stdout.splitlines() if line.strip())
            dirty_known = True

    return GitState(
        available=True,
        is_repo=True,
        repo_root=repo_root,
        git_common_dir=common_dir,
        branch=branch,
        head_sha=head_sha,
        dirty_count=dirty_count,
        is_detached=is_detached,
        identity_uncertain=branch is None,
        dirty_known=dirty_known,
        head_known=head_res is not None,
    )


def check_commit_ancestry(git_state: GitState, recorded_sha: str | None) -> AncestorCheck:
    """Verify whether ``recorded_sha`` is exact, an ancestor of HEAD, diverged, or missing."""
    if not git_state.available and (git_state.identity_uncertain or git_state.is_repo or recorded_sha):
        return AncestorCheck(status="git_unavailable", detail="Git could not verify the workspace")
    if not git_state.is_repo or git_state.repo_root is None:
        return AncestorCheck(status="non_git", detail="Workspace is not a Git repository")
    if not recorded_sha:
        return AncestorCheck(status="no_recorded_sha", detail="No Git revision recorded")
    try:
        recorded_sha = validate_git_sha(recorded_sha)
    except SecurityError as exc:
        return AncestorCheck(status="missing_commit", detail=str(exc))
    if recorded_sha is None:
        return AncestorCheck(status="no_recorded_sha", detail="No Git revision recorded")
    if not git_state.head_known:
        return AncestorCheck(status="git_unavailable", detail="Git could not determine the current HEAD")
    if not git_state.head_sha:
        return AncestorCheck(status="missing_commit", detail="Repository has no HEAD commit yet")

    if recorded_sha == git_state.head_sha:
        return AncestorCheck(status="exact", commits_ahead=0, detail="Matches current HEAD")

    deadline = time.monotonic() + 2.0
    root = git_state.repo_root
    exists_res = _run_git(root, ["cat-file", "-e", f"{recorded_sha}^{{commit}}"], timeout=deadline - time.monotonic())
    if exists_res is None:
        return AncestorCheck(status="git_unavailable", detail="Git timed out checking the recorded revision")
    if exists_res.returncode != 0:
        return AncestorCheck(
            status="missing_commit",
            detail=f"Recorded commit {recorded_sha[:12]} is not present in this repository (history rewritten or pruned).",
        )

    anc = _run_git(
        root,
        ["merge-base", "--is-ancestor", recorded_sha, git_state.head_sha],
        timeout=deadline - time.monotonic(),
    )
    if anc is None or anc.returncode not in (0, 1):
        return AncestorCheck(status="git_unavailable", detail="Git could not determine ancestry")
    if anc.returncode == 0:
        cnt = _run_git(
            root,
            ["rev-list", "--count", f"{recorded_sha}..{git_state.head_sha}"],
            timeout=deadline - time.monotonic(),
        )
        ahead = int(cnt.stdout.strip()) if cnt is not None and cnt.returncode == 0 and cnt.stdout.strip().isdigit() else None
        detail = (
            f"HEAD is {ahead} commit(s) ahead of recorded {recorded_sha[:12]}."
            if ahead is not None
            else f"HEAD is ahead of recorded {recorded_sha[:12]}."
        )
        return AncestorCheck(status="ahead", commits_ahead=ahead, detail=detail)

    return AncestorCheck(
        status="diverged",
        detail=(
            f"Recorded commit {recorded_sha[:12]} is NOT an ancestor of HEAD "
            f"{git_state.head_sha[:12]} (branch switched, reset, amended, or rebased)."
        ),
    )
