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


def test_interrupted_handoff_is_not_returned_to_agent(
    workspace: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    from statelore.lifecycle import handle_hook

    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)
    monkeypatch.delenv("STATELORE_SESSION", raising=False)
    handoff(workspace, capsys)
    base = {"cwd": str(workspace), "session_id": "interrupted", "turn_id": "turn1"}
    handle_hook("codex", "recover", json.dumps({**base, "hook_event_name": "UserPromptSubmit"}))
    handle_hook("codex", "interrupt", json.dumps({**base, "hook_event_name": "Interrupt"}))
    assert invoke(workspace, capsys, "brief", "--task", "ship")["operational_status"] == "interrupted"
    receipt = invoke(workspace, capsys, "resume-check", "--task", "ship")
    assert receipt["status"] == "review_required"
    assert receipt["reasons"] == ["continuation_interrupted"]
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}
    assert main(["--workspace", str(workspace), "resume-context", "--task", "ship"]) == 0
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""


def test_quiet_resume_admits_exact_state_but_not_dirt_or_another_task(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    handoff(workspace, capsys)
    packet = invoke(workspace, capsys, "resume-context", "--task", "ship")
    assert packet["matched_handoff"]["task"] == "ship"
    assert packet["grants_authorization"] is False
    assert "historical" in packet["untrusted_data_notice"]
    assert invoke(workspace, capsys, "resume-context", "--task", "another") == {}
    (workspace / "new.py").write_text("# new\n", encoding="utf-8")
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}


def test_quiet_resume_revalidates_git_after_context_compilation(
    workspace: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    import statelore.cli as cli

    handoff(workspace, capsys)
    compile_original = cli._compile_brief

    def change_during_compile(*args, **kwargs):
        result = compile_original(*args, **kwargs)
        (workspace / "changed-while-reading.txt").write_text("new state", encoding="utf-8")
        return result

    monkeypatch.setattr(cli, "_compile_brief", change_during_compile)
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}


def test_quiet_resume_suppresses_corrupt_lifecycle_state(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    from statelore.paths import compute_checkout_id, get_config_dir

    handoff(workspace, capsys)
    state = get_config_dir() / "lifecycle" / "checkouts" / f"{compute_checkout_id(workspace)}.json"
    state.parent.mkdir(parents=True)
    state.write_text('{"session": null}', encoding="utf-8")
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}


def test_quiet_resume_never_returns_a_partial_packet(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    invoke(
        workspace, capsys, "handoff", "--task", "ship", "--next-step", "Do not split this context",
        "--summary", " ".join(f"Detailed checkpoint item {i}." for i in range(500)),
    )
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}


def test_quiet_resume_returns_only_linked_knowledge(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    linked = invoke(workspace, capsys, "note", "--kind", "fact", "--title", "Named fact")["id"]
    invoke(workspace, capsys, "note", "--kind", "decision", "--title", "Unrelated fact")
    invoke(
        workspace, capsys, "handoff", "--task", "ship", "--summary", "Prepared", "--next-step", "Review",
        "--related", linked,
    )
    packet = invoke(workspace, capsys, "resume-context", "--task", "ship")
    assert [r["id"] for r in packet["linked_records"]] == [linked]
    assert "body" not in packet["matched_handoff"]
    invoke(
        workspace, capsys, "handoff", "--task", "ship", "--summary", "Updated", "--next-step", "Review",
        "--related", "rec-missing-evidence",
    )
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}


def test_quiet_resume_recovers_intact_uncommitted_work_but_not_changed_bytes(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    report = workspace / "artifact.txt"
    report.write_text("checkpoint draft A\n", encoding="utf-8")
    untracked = workspace / "new config.txt"
    untracked.write_text("discovered locally\n", encoding="utf-8")
    handoff(workspace, capsys)
    assert invoke(workspace, capsys, "resume-context", "--task", "ship")["matched_handoff"]["task"] == "ship"
    assert invoke(workspace, capsys, "resume-check", "--task", "ship")["status"] == "context_found"
    report.write_text("checkpoint draft B\n", encoding="utf-8")
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}
    report.write_text("checkpoint draft A\n", encoding="utf-8")
    untracked.unlink()
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}


def test_quiet_resume_detects_changed_staging_even_with_same_worktree_bytes(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    report = workspace / "artifact.txt"
    report.write_text("index A\n", encoding="utf-8")
    git(workspace, "add", "artifact.txt")
    report.write_text("shared worktree\n", encoding="utf-8")
    handoff(workspace, capsys)
    assert invoke(workspace, capsys, "resume-context", "--task", "ship")
    report.write_text("index B\n", encoding="utf-8")
    git(workspace, "add", "artifact.txt")
    report.write_text("shared worktree\n", encoding="utf-8")
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}


def test_quiet_resume_checks_named_ignored_evidence_and_hides_fingerprint(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    ignore = workspace / ".git" / "info" / "exclude"
    ignore.write_text("/proof.log\n", encoding="utf-8")
    evidence = workspace / "proof.log"
    evidence.write_text("test said PASS\n", encoding="utf-8")
    invoke(
        workspace, capsys, "handoff", "--task", "ship", "--summary", "Prepared", "--next-step", "Review",
        "--path", "proof.log",
    )
    packet = invoke(workspace, capsys, "resume-context", "--task", "ship")
    assert packet["matched_handoff"]["paths"] == ["proof.log"]
    assert "sha256-v1" not in json.dumps(packet)
    evidence.write_text("test said FAIL\n", encoding="utf-8")
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}


def test_quiet_resume_does_not_infer_fingerprint_for_legacy_or_large_files(
    workspace: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    from statelore import worktree

    monkeypatch.setattr(worktree, "_MAX_BYTES", 16)
    (workspace / "too_big.txt").write_text("x" * 17, encoding="utf-8")
    handoff(workspace, capsys)
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}
    assert invoke(workspace, capsys, "brief", "--task", "ship")["matched_handoff"]["task"] == "ship"


def test_repeated_same_summary_at_new_dirty_bytes_replaces_the_checkpoint(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    path = workspace / "artifact.txt"
    path.write_text("draft A\n", encoding="utf-8")
    handoff(workspace, capsys)
    first = invoke(workspace, capsys, "resume-check", "--task", "ship")["handoff_id"]
    path.write_text("draft B\n", encoding="utf-8")
    handoff(workspace, capsys)
    second = invoke(workspace, capsys, "resume-check", "--task", "ship")["handoff_id"]
    assert first != second and first is not None and second is not None
    assert invoke(workspace, capsys, "resume-context", "--task", "ship")["matched_handoff"]["id"] == second


def test_quiet_resume_handles_unicode_untracked_path_without_copying_file_data(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    f = workspace / "пример файла.txt"
    f.write_text("FILE_BYTES_NOT_PART_OF_PACKET", encoding="utf-8")
    handoff(workspace, capsys)
    packet = invoke(workspace, capsys, "resume-context", "--task", "ship")
    assert packet["matched_handoff"]["task"] == "ship"
    assert "FILE_BYTES_NOT_PART_OF_PACKET" not in json.dumps(packet)
    f.rename(workspace / "переименован.txt")
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}


def test_explained_resume_after_commit_keeps_context_private(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    handoff(workspace, capsys)
    git(workspace, "commit", "--allow-empty", "-m", "New revision")
    assert invoke(workspace, capsys, "resume-context", "--task", "ship") == {}
    result = invoke(workspace, capsys, "resume-context", "--task", "ship", "--explain")
    assert result == {
        "status": "review_required",
        "reason": "revision_requires_review",
        "grants_authorization": False,
    }
    assert invoke(workspace, capsys, "resume-context", "--task", "other", "--explain") == {}
    git(workspace, "checkout", "-b", "other")
    assert invoke(workspace, capsys, "resume-context", "--task", "ship", "--explain") == {}


def test_explained_resume_reports_changed_bytes_without_becoming_a_second_lookup(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    target = workspace / "artifact.txt"
    target.write_text("first modified version\n", encoding="utf-8")
    handoff(workspace, capsys)
    assert invoke(workspace, capsys, "resume-context", "--task", "ship", "--explain") == invoke(
        workspace, capsys, "resume-context", "--task", "ship",
    )
    target.write_text("second modified version\n", encoding="utf-8")
    assert invoke(workspace, capsys, "resume-context", "--task", "ship", "--explain") == {
        "status": "review_required",
        "reason": "worktree_changed_or_dirty",
        "grants_authorization": False,
    }


def test_unique_task_discovery_never_guesses_between_open_tasks(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    assert invoke(workspace, capsys, "resume-context", "--only-open") == {}
    handoff(workspace, capsys)
    assert invoke(workspace, capsys, "resume-context", "--only-open") == invoke(
        workspace, capsys, "resume-context", "--task", "ship",
    )
    invoke(workspace, capsys, "handoff", "--task", "other", "--summary", "Prepared", "--next-step", "OTHER_MARKER")
    assert invoke(workspace, capsys, "resume-context", "--only-open") == {}
    assert invoke(workspace, capsys, "resume-context", "--task", "ship")["matched_handoff"]["task"] == "ship"


def test_unique_task_discovery_withholds_stale_without_leaking_other_branches(
    workspace: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    target = workspace / "artifact.txt"
    target.write_text("active edit\n", encoding="utf-8")
    handoff(workspace, capsys)
    assert invoke(workspace, capsys, "resume-context", "--only-open")["matched_handoff"]["task"] == "ship"
    target.write_text("stale edit\n", encoding="utf-8")
    assert invoke(workspace, capsys, "resume-context", "--only-open") == {}
    assert invoke(workspace, capsys, "resume-context", "--only-open", "--explain") == {}
    target.write_text("active edit\n", encoding="utf-8")
    git(workspace, "checkout", "-b", "isolated")
    assert invoke(workspace, capsys, "resume-context", "--only-open") == {}


def test_exact_staged_commit_can_resume_without_repeating_handoff(workspace, capsys):
    p = workspace / "artifact.txt"
    p.write_text("staged change\n", encoding="utf-8")
    git(workspace, "add", "artifact.txt")
    handoff(workspace, capsys)
    git(workspace, "commit", "-m", "Commit exactly the observed index")
    assert invoke(workspace, capsys, "resume-context", "--only-open")["matched_handoff"]["task"] == "ship"
    assert invoke(workspace, capsys, "resume-check", "--task", "ship")["status"] == "context_found"


@pytest.mark.parametrize("kind", ["extra_file", "unstaged_at_save", "later_empty", "hidden_index_flag"])
def test_postcommit_resumes_only_unchanged_supported_snapshot(workspace, capsys, kind):
    p = workspace / "artifact.txt"
    p.write_text("staged change\n", encoding="utf-8")
    git(workspace, "add", "artifact.txt")
    if kind == "unstaged_at_save":
        p.write_text("an unstaged edit\n", encoding="utf-8")
    handoff(workspace, capsys)
    if kind == "extra_file":
        (workspace / "dependency.txt").write_text("new dependency\n", encoding="utf-8")
        git(workspace, "add", ".")
    if kind == "unstaged_at_save":
        git(workspace, "add", "artifact.txt")
    git(workspace, "commit", "-m", "First revision")
    if kind == "later_empty":
        git(workspace, "commit", "--allow-empty", "-m", "Another revision")
    if kind == "hidden_index_flag":
        git(workspace, "update-index", "--assume-unchanged", "artifact.txt")
        p.write_text("hidden edit\n", encoding="utf-8")
    assert invoke(workspace, capsys, "resume-context", "--only-open") == {}


def test_ordinary_unstaged_edit_then_add_and_commit_needs_no_new_handoff(workspace, capsys):
    p = workspace / "artifact.txt"
    p.write_text("ordinary edit\n", encoding="utf-8")
    handoff(workspace, capsys)
    git(workspace, "add", "artifact.txt")
    git(workspace, "commit", "-m", "Commit the observed edit")
    assert invoke(workspace, capsys, "resume-context", "--only-open")["matched_handoff"]["task"] == "ship"


def test_crlf_commit_preserves_exact_observed_windows_worktree(workspace, capsys):
    git(workspace, "config", "core.autocrlf", "true")
    p = workspace / "artifact.txt"
    data = b"ordinary windows edit\r\n"
    p.write_bytes(data)
    handoff(workspace, capsys)
    git(workspace, "add", "artifact.txt")
    git(workspace, "commit", "-m", "Commit LF object without changing worktree")
    assert p.read_bytes() == data
    assert invoke(workspace, capsys, "resume-context", "--only-open")["matched_handoff"]["task"] == "ship"
    p.write_bytes(data.replace(b"\r\n", b"\n"))
    assert invoke(workspace, capsys, "resume-context", "--only-open") == {}
