"""Public continuation contract: read live state, never infer authority."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from statelore.cli import main


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "memory"))
    monkeypatch.delenv("STATELORE_STORE", raising=False)
    monkeypatch.delenv("STATELORE_CONFIG_DIR", raising=False)
    repo = tmp_path / "work"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Fixture")
    git(repo, "config", "user.email", "fixture@example.invalid")
    (repo / "artifact.txt").write_text("first checkpoint\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "root")
    return repo


def invoke(repo: Path, capsys: pytest.CaptureFixture[str], *args: str) -> dict:
    assert main(["--workspace", str(repo), "--format", "json", *args]) == 0
    return json.loads(capsys.readouterr().out)


def test_scoped_search_keeps_project_facts_visible(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    old = invoke(workspace, capsys, "note", "--kind", "fact", "--title", "shared contract")["id"]
    git(workspace, "checkout", "-b", "side")
    new = invoke(
        workspace, capsys, "note", "--kind", "fact", "--title", "side contract",
        "--scope", "branch", "--supersedes", old,
    )["id"]
    assert [r["id"] for r in invoke(workspace, capsys, "search", "contract")["matches"]] == [new]
    git(workspace, "checkout", "main")
    assert [r["id"] for r in invoke(workspace, capsys, "search", "contract")["matches"]] == [old]


def handoff(workspace: Path, capsys: pytest.CaptureFixture[str], status: str = "open") -> None:
    invoke(
        workspace, capsys, "handoff", "--task", "ship", "--summary", "Prepared",
        "--next-step", "PRIVATE_MARKER_NOT_FOR_STATUS", "--status", status,
    )


def test_resume_checks_worktree_even_if_git_hides_new_files(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    handoff(workspace, capsys)
    receipt = invoke(workspace, capsys, "resume-check", "--task", "ship")
    assert receipt["status"] == "context_found"
    assert receipt["grants_authorization"] is False
    assert "PRIVATE_MARKER_NOT_FOR_STATUS" not in json.dumps(receipt)
    git(workspace, "config", "status.showUntrackedFiles", "no")
    (workspace / "new.py").write_text("# new\n", encoding="utf-8")
    receipt = invoke(workspace, capsys, "resume-check", "--task", "ship")
    assert receipt["status"] == "review_required"
    assert receipt["reasons"] == ["worktree_changed_or_dirty"]


def test_resume_never_treats_blocked_completed_or_wrong_branch_as_ready(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    handoff(workspace, capsys)
    git(workspace, "checkout", "-b", "side")
    assert invoke(workspace, capsys, "resume-check", "--task", "ship")["status"] == "not_ready"
    git(workspace, "checkout", "main")
    handoff(workspace, capsys, "blocked")
    assert invoke(workspace, capsys, "resume-check", "--task", "ship")["reasons"] == ["handoff_blocked"]
    handoff(workspace, capsys, "completed")
    assert invoke(workspace, capsys, "resume-check", "--task", "ship")["status"] == "no_context"


def test_same_sha_and_dirty_count_are_not_an_evidence_receipt(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    target = workspace / "artifact.txt"
    target.write_text("test said PASS\n", encoding="utf-8")
    handoff(workspace, capsys)
    target.write_text("test said FAIL\n", encoding="utf-8")
    receipt = invoke(workspace, capsys, "resume-check", "--task", "ship")
    assert receipt["status"] == "review_required"
    assert receipt["reasons"] == ["worktree_changed_or_dirty"]


def test_unrelated_conflict_does_not_block_an_explicit_task(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    for label in ["one", "two"]:
        invoke(workspace, capsys, "note", "--kind", "fact", "--topic", "other", "--title", f"Other {label}")
    handoff(workspace, capsys)
    assert invoke(workspace, capsys, "resume-check", "--task", "ship")["status"] == "context_found"
