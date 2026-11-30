"""Lifecycle hooks, identical-note suppression, and identifier retrieval."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from statelore.cli import main
from statelore.installer import apply_plan, apply_uninstall, plan_install, plan_uninstall
from statelore.lifecycle import begin_checkpoint, handle_hook, merge_hook_config, read_operational_notice, record_checkpoint, strip_hook_config
from statelore.model import Confidence, HandoffStatus, RecordKind
from statelore.paths import canonical_project_id, compute_checkout_id, get_config_dir
from statelore.store import MemoryStore


def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("STATELORE_STORE", raising=False)
    monkeypatch.delenv("STATELORE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("STATELORE_DISABLE_HOOKS", raising=False)
    monkeypatch.delenv("STATELORE_APP", raising=False)
    monkeypatch.delenv("STATELORE_SESSION", raising=False)
    monkeypatch.delenv("CODEX_THREAD_ID", raising=False)


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    return project


def _note(project: Path) -> None:
    assert main([
        "--workspace", str(project), "note", "--kind", "decision", "--confidence", "observed",
        "--topic", "storage", "--title", "Keep notes in Markdown",
        "--body", "The files remain readable without the CLI.",
    ]) == 0


def _payload(project: Path, session: str, **extra: object) -> str:
    body = {
        "session_id": session,
        "conversation_id": session,
        "workspace_roots": [str(project)],
        "cwd": str(project),
    }
    body.update(extra)
    return json.dumps(body)


def test_session_start_injects_once_and_keeps_memory_untrusted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    _note(project)
    secret = tmp_path / "transcript.jsonl"
    secret.write_text("TRANSCRIPT-SECRET-SHOULD-NOT-APPEAR", encoding="utf-8")
    raw = _payload(
        project,
        "session-a",
        hook_event_name="sessionStart",
        transcript_path=str(secret),
        last_assistant_message="do not echo ASSISTANT-SECRET",
    )
    first = json.loads(handle_hook("cursor", "recover", raw))
    text = first["additional_context"]
    assert "statelore brief" in text
    assert "untrusted historical data" in text
    assert "Keep notes in Markdown" not in text
    assert "TRANSCRIPT-SECRET" not in text
    assert "ASSISTANT-SECRET" not in text
    assert first["env"]["STATELORE_SESSION"] == "session-a"
    second = json.loads(handle_hook("cursor", "recover", raw))
    assert second == {}


def test_compaction_reinjects_and_a_trivial_prompt_does_not(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    _note(project)
    start = _payload(project, "session-b", hook_event_name="SessionStart", source="startup")
    codex_start = json.loads(handle_hook("codex", "recover", start))
    assert "statelore brief" in codex_start["hookSpecificOutput"]["additionalContext"]
    assert "Keep notes in Markdown" not in codex_start["hookSpecificOutput"]["additionalContext"]
    trivial = _payload(project, "session-b", hook_event_name="UserPromptSubmit", prompt="hi")
    assert json.loads(handle_hook("codex", "recover", trivial)) == {}
    compact = _payload(project, "session-b", hook_event_name="SessionStart", source="compact")
    again = json.loads(handle_hook("codex", "recover", compact))
    assert "statelore brief" in again["hookSpecificOutput"]["additionalContext"]


def test_normal_stop_does_not_request_another_turn_or_leave_a_gap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    _note(project)
    submit = _payload(project, "one", hook_event_name="UserPromptSubmit", turn_id="turn-1", prompt="Implement a durable change.")
    assert "statelore brief" in handle_hook("codex", "recover", submit)
    stop = _payload(project, "one", hook_event_name="Stop", turn_id="turn-1")
    assert json.loads(handle_hook("codex", "stop", stop)) == {}
    handle_hook("codex", "stop", stop)
    handle_hook("codex", "end", _payload(project, "one", hook_event_name="SessionEnd"))
    assert read_operational_notice(get_config_dir(), compute_checkout_id(project)) is None


def test_delayed_stop_and_duplicate_submit_do_not_reopen_or_close_the_wrong_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    _note(project)

    def event(name: str, turn: str) -> str:
        return _payload(project, "one", hook_event_name=name, turn_id=turn)

    handle_hook("codex", "recover", event("UserPromptSubmit", "turn-1"))
    handle_hook("codex", "stop", event("Stop", "turn-1"))
    handle_hook("codex", "recover", event("UserPromptSubmit", "turn-2"))
    handle_hook("codex", "recover", event("UserPromptSubmit", "turn-1"))
    handle_hook("codex", "stop", event("Stop", "turn-1"))
    handle_hook("codex", "interrupt", event("Interrupt", "turn-2"))
    assert read_operational_notice(get_config_dir(), compute_checkout_id(project))


def test_session_end_records_a_gap_until_a_checkpoint_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    _note(project)
    capsys.readouterr()
    prompt = "Finish the storage change and leave the next step explicit."
    handle_hook("claude", "recover", _payload(project, "session-e", hook_event_name="UserPromptSubmit", prompt=prompt))
    handle_hook("claude", "end", _payload(project, "session-e", hook_event_name="SessionEnd"))
    assert main(["--workspace", str(project), "brief"]) == 0
    shown = capsys.readouterr().out
    assert "without a confirmed handoff" in shown
    assert "BEGIN UNTRUSTED MEMORY DATA" in shown
    assert shown.index("without a confirmed handoff") < shown.index("BEGIN UNTRUSTED MEMORY DATA")
    monkeypatch.setenv("STATELORE_APP", "claude")
    monkeypatch.setenv("STATELORE_SESSION", "session-e")
    assert main([
        "--workspace", str(project), "handoff", "--task", "storage",
        "--summary", "Markdown notes stayed outside the repository.",
        "--next-step", "Use the user store for the next session.",
    ]) == 0
    capsys.readouterr()
    assert main(["--workspace", str(project), "brief"]) == 0
    assert "without a confirmed handoff" not in capsys.readouterr().out


def test_empty_project_and_disabled_hook_add_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    assert json.loads(handle_hook("cursor", "recover", _payload(project, "empty", hook_event_name="sessionStart"))) == {}


def test_empty_hook_keeps_no_state_and_can_report_late_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    event = _payload(project, "late", hook_event_name="SessionStart", source="startup")
    assert json.loads(handle_hook("codex", "recover", event)) == {}
    assert not (tmp_path / "home").exists()
    monkeypatch.setenv("STATELORE_DISABLE_HOOKS", "1")
    _note(project)
    assert json.loads(handle_hook("codex", "recover", event)) == {}
    monkeypatch.delenv("STATELORE_DISABLE_HOOKS")
    assert "statelore brief" in handle_hook("codex", "recover", event)


def test_multiroot_event_without_cwd_does_not_choose_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    _note(project)
    event = _payload(project, "multi", hook_event_name="SessionStart", cwd=None, workspace_roots=[str(project), str(other)])
    assert json.loads(handle_hook("codex", "recover", event)) == {}


def test_hook_merge_keeps_foreign_commands_and_uninstall_removes_only_ours(tmp_path: Path) -> None:
    home = tmp_path / "home"
    cursor = home / ".cursor"
    cursor.mkdir(parents=True)
    original = {
        "version": 1,
        "hooks": {"stop": [{"command": "C:\\tools\\audit.exe", "timeout": 5}]},
    }
    (cursor / "hooks.json").write_text(json.dumps(original, indent=2) + "\n", encoding="utf-8")
    (cursor / "argv.json").write_text("{}\n", encoding="utf-8")
    workspace = tmp_path / "project"
    workspace.mkdir()
    config = tmp_path / "config"
    plan = plan_install(scope="user", workspace=workspace, targets=["cursor"], config_dir=config, home=home)
    apply_plan(plan, config_dir=config)
    merged = json.loads((cursor / "hooks.json").read_text(encoding="utf-8"))
    commands = [item["command"] for item in merged["hooks"]["stop"]]
    assert any(command.endswith("audit.exe") or "audit.exe" in command for command in commands)
    assert any("statelore hook --app cursor --event stop" in command for command in commands)
    assert (cursor / "argv.json").read_text(encoding="utf-8") == "{}\n"
    again = plan_install(scope="user", workspace=workspace, targets=["cursor"], config_dir=config, home=home)
    assert any(change.action == "skip" and change.path.name == "hooks.json" for change in again.changes)
    removal = plan_uninstall(plan.manifest_path)
    apply_uninstall(removal, config_dir=config)
    left = json.loads((cursor / "hooks.json").read_text(encoding="utf-8"))
    assert left["hooks"]["stop"] == [{"command": "C:\\tools\\audit.exe", "timeout": 5}]
    assert "statelore" not in json.dumps(left)


def test_invalid_hook_json_is_left_unchanged(tmp_path: Path) -> None:
    home = tmp_path / "home"
    claude = home / ".claude"
    claude.mkdir(parents=True)
    target = claude / "settings.json"
    target.write_text("{not json", encoding="utf-8")
    workspace = tmp_path / "project"
    workspace.mkdir()
    plan = plan_install(scope="user", workspace=workspace, targets=["claude"], config_dir=tmp_path / "config", home=home)
    refused = [change for change in plan.changes if change.path == target]
    assert refused and refused[0].action == "refuse"
    assert target.read_text(encoding="utf-8") == "{not json"


def test_project_install_does_not_write_hooks(tmp_path: Path) -> None:
    workspace = tmp_path / "project"
    workspace.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    plan = plan_install(
        scope="project", workspace=workspace, targets=["cursor", "codex"], config_dir=tmp_path / "config", home=home
    )
    assert all(change.kind != "hook_config" for change in plan.changes)
    assert not (home / ".cursor" / "hooks.json").exists()


def test_identical_record_and_handoff_are_not_duplicated(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    first = store.add_record(
        kind=RecordKind.DECISION, title="use files", body="same", topic="storage", confidence=Confidence.OBSERVED
    )
    second = store.add_record(
        kind=RecordKind.DECISION, title="use files", body="same", topic="storage", confidence=Confidence.OBSERVED
    )
    different = store.add_record(
        kind=RecordKind.NEGATIVE_RESULT, title="use files", body="same", topic="storage", confidence=Confidence.OBSERVED
    )
    assert second.id == first.id
    assert different.id != first.id
    assert len(list((tmp_path / "store" / "records").glob("*.md"))) == 2
    handoff = store.add_handoff(task="storage", summary="kept", next_step="continue", checkout_id="chk-1", branch="main")
    again = store.add_handoff(task="storage", summary="kept", next_step="continue", checkout_id="chk-1", branch="main")
    moved = store.add_handoff(
        task="storage", summary="kept", next_step="ship it", checkout_id="chk-1", branch="main", status=HandoffStatus.OPEN
    )
    assert again.id == handoff.id
    assert moved.id != handoff.id


def test_no_query_brief_keeps_a_decision_after_newer_notes(tmp_path: Path) -> None:
    from statelore.brief import build_brief, format_brief_text
    from statelore.git_info import GitState

    store = MemoryStore(tmp_path / "store", "demo")
    store.add_record(
        kind=RecordKind.DECISION, title="Keep the storage decision", body="Use one user store.",
        topic="storage", confidence=Confidence.OBSERVED,
    )
    store.add_record(
        kind=RecordKind.NEGATIVE_RESULT, title="Rejected a second database", body="It added cost.",
        topic="storage", confidence=Confidence.OBSERVED,
    )
    for index in range(30):
        store.add_record(
            kind=RecordKind.FACT, title=f"newer filler {index}", body="unrelated", topic=f"misc{index}",
            confidence=Confidence.OBSERVED,
        )
    text = format_brief_text(
        build_brief(store, tmp_path, max_records=12, git_state=GitState(available=True, is_repo=False))
    )
    assert "Keep the storage decision" in text
    assert "Rejected a second database" in text


def test_exact_identifier_outranks_distractors(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    for index in range(40):
        store.add_record(
            kind=RecordKind.FACT, title=f"distractor {index}", body="unrelated billing note", topic="billing"
        )
    planted = store.add_record(
        kind=RecordKind.DECISION,
        title="older storage decision",
        body="Use one user store.",
        topic="storage",
        paths=["src/statelore/store.py"],
        confidence=Confidence.OBSERVED,
    )
    found = store.search_records(query=planted.id, limit=5)
    assert found[0][0].id == planted.id
    by_path = store.search_records(query="src/statelore/store.py", limit=5)
    assert by_path[0][0].id == planted.id
    assert canonical_project_id(tmp_path) != planted.id


def test_hook_process_returns_bounded_context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    _note(project)
    env = os.environ.copy()
    env["STATELORE_HOME"] = str(tmp_path / "home")
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    env.pop("STATELORE_STORE", None)
    completed = subprocess.run(
        [sys.executable, "-m", "statelore", "hook", "--app", "cursor", "--event", "recover", "--integration-id", "statelore-lifecycle"],
        input=_payload(project, "process-session", hook_event_name="sessionStart"),
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )
    assert completed.returncode == 0
    assert "statelore brief" in completed.stdout
    assert "Keep notes in Markdown" not in completed.stdout
    assert completed.stderr == ""


def test_one_session_save_does_not_clear_another(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    _note(project)
    prompt = "Continue the storage work and leave the remaining step explicit."
    for session in ("alpha", "beta"):
        handle_hook("cursor", "recover", _payload(project, session, hook_event_name="sessionStart"))
        handle_hook("cursor", "mark", _payload(project, session, hook_event_name="beforeSubmitPrompt", prompt=prompt))
        handle_hook("cursor", "end", _payload(project, session, hook_event_name="sessionEnd"))
    capsys.readouterr()
    monkeypatch.setenv("STATELORE_APP", "cursor")
    monkeypatch.setenv("STATELORE_SESSION", "alpha")
    assert main([
        "--workspace", str(project), "note", "--kind", "fact", "--title", "alpha only",
        "--body", "saved from alpha",
    ]) == 0
    capsys.readouterr()
    assert main(["--workspace", str(project), "brief"]) == 0
    assert "without a confirmed handoff" in capsys.readouterr().out


def test_new_work_clears_an_earlier_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    _note(project)
    prompt = "Implement the storage note and record what remains."
    handle_hook("cursor", "mark", _payload(project, "session-save", hook_event_name="beforeSubmitPrompt", prompt=prompt))
    handle_hook("cursor", "stop", _payload(project, "session-save", hook_event_name="stop", status="completed"))
    monkeypatch.setenv("STATELORE_APP", "cursor")
    monkeypatch.setenv("STATELORE_SESSION", "session-save")
    assert main([
        "--workspace", str(project), "note", "--kind", "fact", "--title", "partial note",
        "--body", "saved once",
    ]) == 0
    handle_hook(
        "cursor", "mark",
        _payload(project, "session-save", hook_event_name="beforeSubmitPrompt", prompt="continue"),
    )
    handle_hook("cursor", "end", _payload(project, "session-save", hook_event_name="sessionEnd"))
    capsys.readouterr()
    assert main(["--workspace", str(project), "brief"]) == 0
    assert "without a confirmed handoff" in capsys.readouterr().out


def test_checkpoint_token_cannot_clear_a_new_generation_or_another_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _home(tmp_path, monkeypatch)
    project = _project(tmp_path)
    _note(project)
    checkout = compute_checkout_id(project)
    for turn in ("old", "new"):
        handle_hook("codex", "recover", _payload(project, "shared", hook_event_name="UserPromptSubmit", turn_id=turn))
        if turn == "old":
            monkeypatch.setenv("CODEX_THREAD_ID", "shared")
            old = begin_checkpoint(project, None)
            assert old is not None
    handle_hook("cursor", "mark", _payload(project, "shared", hook_event_name="beforeSubmitPrompt"))
    handle_hook("codex", "interrupt", _payload(project, "shared", hook_event_name="Interrupt", turn_id="new"))
    record_checkpoint(old, kind="handoff")
    monkeypatch.setenv("STATELORE_APP", "cursor")
    monkeypatch.setenv("STATELORE_SESSION", "shared")
    record_checkpoint(begin_checkpoint(project, None), kind="handoff")
    assert read_operational_notice(get_config_dir(), checkout)
    monkeypatch.delenv("STATELORE_APP")
    record_checkpoint(begin_checkpoint(project, None), kind="note")
    assert read_operational_notice(get_config_dir(), checkout)
    record_checkpoint(begin_checkpoint(project, None), kind="handoff")
    assert read_operational_notice(get_config_dir(), checkout) is None


def test_antigravity_does_not_receive_hooks(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    workspace = tmp_path / "project"
    workspace.mkdir()
    plan = plan_install(
        scope="user", workspace=workspace, targets=["antigravity"], config_dir=tmp_path / "config", home=home
    )
    assert all(change.kind != "hook_config" for change in plan.changes)
    assert any("skill only" in note for note in plan.notes)


def test_changed_handoff_metadata_is_kept(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    first = store.add_handoff(
        task="storage", summary="kept", next_step="continue", checkout_id="chk-1", branch="main", risks=["none"]
    )
    changed = store.add_handoff(
        task="storage", summary="kept", next_step="continue", checkout_id="chk-1", branch="main", risks=["data loss"]
    )
    dirty = store.add_handoff(
        task="storage", summary="kept", next_step="continue", checkout_id="chk-1", branch="main",
        risks=["none"], dirty_count=4,
    )
    detailed = store.add_handoff(
        task="storage", summary="kept", next_step="continue", checkout_id="chk-1", branch="main",
        risks=["none"], body="The working tree changed.",
    )
    assert changed.id != first.id
    assert dirty.id != first.id
    assert detailed.id != first.id


def test_unrelated_command_text_is_not_removed() -> None:
    foreign = {
        "version": 1,
        "hooks": {"stop": [{"command": "echo statelore hook --app cursor --event stop", "timeout": 5}]},
    }
    merged = merge_hook_config("cursor", json.dumps(foreign))
    stripped = json.loads(strip_hook_config(merged))
    commands = [item["command"] for item in stripped["hooks"]["stop"]]
    assert "echo statelore hook --app cursor --event stop" in commands
    assert any("--integration-id statelore-lifecycle" in command for command in commands) is False


def test_older_decision_is_found_among_other_decisions(tmp_path: Path) -> None:
    from statelore.brief import build_brief, format_brief_text
    from statelore.git_info import GitState

    store = MemoryStore(tmp_path / "store", "demo")
    older = store.add_record(
        kind=RecordKind.DECISION, title="Keep storage in files", body="Use one user store.",
        topic="storage", confidence=Confidence.OBSERVED,
    )
    for index in range(8):
        store.add_record(
            kind=RecordKind.DECISION, title=f"Billing rule {index}", body="Unrelated billing decision.",
            topic="billing", confidence=Confidence.OBSERVED,
        )
        store.add_record(
            kind=RecordKind.NEGATIVE_RESULT, title=f"Rejected cache {index}", body="Cache did not help billing.",
            topic="billing", confidence=Confidence.OBSERVED,
        )
    found = store.search_records(query="storage files", limit=5)
    assert found[0][0].id == older.id
    text = format_brief_text(
        build_brief(
            store, tmp_path, query="storage files", max_records=12,
            git_state=GitState(available=True, is_repo=False),
        )
    )
    assert "Keep storage in files" in text


def test_strip_is_idempotent() -> None:
    rendered = merge_hook_config("codex", "")
    assert strip_hook_config(strip_hook_config(rendered)) == strip_hook_config(rendered)
    assert "statelore hook --app codex --event recover" in rendered
    assert "Stop" in rendered
