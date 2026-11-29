"""Optional Git repository inspection and provenance verification.

StateLore works with or without Git. When Git is unavailable or the workspace
is not a Git repository, functions degrade cleanly to ``non_git`` / ``git_unavailable``.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from statelore.errors import SecurityError

_GIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")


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


@dataclass(frozen=True)
class AncestorCheck:
    """Result of comparing a recorded commit SHA against current HEAD."""

    status: str  # exact | ahead | diverged | missing_commit | non_git | git_unavailable | no_recorded_sha
    commits_ahead: int | None = None
    detail: str = ""


def _run_git(cwd: Path, args: list[str], *, timeout: float = 5.0) -> subprocess.CompletedProcess[str] | None:
    if shutil.which("git") is None:
        return None
    try:
        return subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def inspect_git(workspace: Path) -> GitState:
    """Inspect optional Git state for ``workspace``."""
    resolved = workspace.resolve()
    if shutil.which("git") is None:
        return GitState(available=False, is_repo=False)

    top = _run_git(resolved, ["rev-parse", "--show-toplevel"])
    if top is None or top.returncode != 0 or not top.stdout.strip():
        return GitState(available=True, is_repo=False)

    repo_root = Path(top.stdout.strip()).resolve()

    common_dir: Path | None = None
    common = _run_git(repo_root, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    if common is not None and common.returncode == 0 and common.stdout.strip():
        common_dir = Path(common.stdout.strip()).resolve()
    else:
        # Fallback for older git versions without --path-format=absolute
        common_rel = _run_git(repo_root, ["rev-parse", "--git-common-dir"])
        if common_rel is not None and common_rel.returncode == 0 and common_rel.stdout.strip():
            raw_common = Path(common_rel.stdout.strip())
            common_dir = raw_common.resolve() if raw_common.is_absolute() else (repo_root / raw_common).resolve()

    head_sha: str | None = None
    head_res = _run_git(repo_root, ["rev-parse", "--verify", "HEAD"])
    if head_res is not None and head_res.returncode == 0 and head_res.stdout.strip():
        head_sha = head_res.stdout.strip()

    branch: str | None = None
    is_detached = False
    sym = _run_git(repo_root, ["symbolic-ref", "--short", "HEAD"])
    if sym is not None and sym.returncode == 0 and sym.stdout.strip():
        branch = sym.stdout.strip()
    elif head_sha is not None:
        is_detached = True
        branch = f"detached@{head_sha[:10]}"

    dirty_count = 0
    status_res = _run_git(repo_root, ["status", "--porcelain"])
    if status_res is not None and status_res.returncode == 0:
        dirty_count = sum(1 for line in status_res.stdout.splitlines() if line.strip())

    return GitState(
        available=True,
        is_repo=True,
        repo_root=repo_root,
        git_common_dir=common_dir,
        branch=branch,
        head_sha=head_sha,
        dirty_count=dirty_count,
        is_detached=is_detached,
    )


def check_commit_ancestry(git_state: GitState, recorded_sha: str | None) -> AncestorCheck:
    """Verify whether ``recorded_sha`` is exact, an ancestor of HEAD, diverged, or missing."""
    if not git_state.available:
        return AncestorCheck(status="git_unavailable", detail="git executable not found on PATH")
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
    if not git_state.head_sha:
        return AncestorCheck(status="missing_commit", detail="Repository has no HEAD commit yet")

    if recorded_sha == git_state.head_sha:
        return AncestorCheck(status="exact", commits_ahead=0, detail="Matches current HEAD")

    exists_res = _run_git(git_state.repo_root, ["cat-file", "-e", f"{recorded_sha}^{{commit}}"])
    if exists_res is None or exists_res.returncode != 0:
        return AncestorCheck(
            status="missing_commit",
            detail=f"Recorded commit {recorded_sha[:12]} is not present in this repository (history rewritten or pruned).",
        )

    anc = _run_git(
        git_state.repo_root,
        ["merge-base", "--is-ancestor", recorded_sha, git_state.head_sha],
    )
    if anc is not None and anc.returncode == 0:
        cnt = _run_git(
            git_state.repo_root,
            ["rev-list", "--count", f"{recorded_sha}..{git_state.head_sha}"],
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
