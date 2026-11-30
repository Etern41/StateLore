from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from statelore.cli import main
from statelore.installer import detect_environment
from statelore.lifecycle import _read_state, begin_checkpoint, handle_hook, read_operational_notice, record_checkpoint
from statelore.paths import compute_checkout_id, get_config_dir, resolve_project_store_dir


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "statelore"))
    for name in ("STATELORE_CONFIG_DIR", "STATELORE_STORE", "STATELORE_APP", "STATELORE_SESSION", "CODEX_THREAD_ID"):
        monkeypatch.delenv(name, raising=False)
    workspace = tmp_path / "project"
    workspace.mkdir()
    assert main([
        "--workspace", str(workspace), "note", "--kind", "decision", "--title", "Store as Markdown", "--body", "For recovery",
    ]) == 0
    return workspace


def _event(project: Path, app: str, action: str, name: str, session: str, **fields: object) -> dict[str, Any]:
    payload = {"cwd": str(project), "session_id": session, "hook_event_name": name, **fields}
    outcome: dict[str, Any] = json.loads(handle_hook(app, action, json.dumps(payload)))
    return outcome


def _state(project: Path) -> dict[str, dict[str, Any]]:
    return _read_state(get_config_dir(), compute_checkout_id(project))


def _notice(project: Path) -> str | None:
    return read_operational_notice(get_config_dir(), compute_checkout_id(project))


def test_reminder_admits_a_case_variant_memory_filename(project: Path) -> None:
    _, store, _ = resolve_project_store_dir(project)
    record, = (store / "records").glob("*.md")
    temporary = record.rename(record.with_suffix(".tmp"))
    temporary.rename(record.with_suffix(".MD"))
    outcome = _event(project, "codex", "recover", "SessionStart", "uppercase-extension")
    assert outcome.get("hookSpecificOutput", {}).get("additionalContext")


def test_normal_session_end_without_stop_reports_unknown(project: Path) -> None:
    _event(project, "codex", "recover", "UserPromptSubmit", "a", turn_id="t1")
    _event(project, "codex", "end", "SessionEnd", "a", reason="other")
    entry, = _state(project).values()
    assert entry.get("outcome") == "unknown"
    assert "outcome is unknown" in (_notice(project) or "")
    _event(project, "codex", "stop", "Stop", "a", turn_id="t1")
    assert _notice(project) is None


def test_missing_terminal_events_are_unknown_until_evidence_arrives(project: Path) -> None:
    _event(project, "codex", "recover", "UserPromptSubmit", "missing", turn_id="old")
    snapshot = _state(project)
    assert "outcome is unknown" in (_notice(project) or "")
    assert snapshot == _state(project)
    _event(project, "codex", "recover", "SessionStart", "fresh", source="startup")
    _event(project, "codex", "stop", "Stop", "missing", turn_id="old")
    assert _notice(project) is None


def test_current_active_turn_is_not_its_own_warning(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODEX_THREAD_ID", "current")
    _event(project, "codex", "recover", "UserPromptSubmit", "current", turn_id="t1")
    assert _notice(project) is None
    _event(project, "codex", "recover", "UserPromptSubmit", "current", turn_id="t2")
    assert "outcome is unknown" in (_notice(project) or "")


def test_cli_notice_is_scoped_to_the_current_branch(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    subprocess.run(["git", "init", "-b", "first", "-q", str(project)], check=True)
    assert main([
        "--workspace", str(project), "note", "--kind", "decision", "--title", "Store as Markdown", "--body", "For recovery",
    ]) == 0
    _event(project, "codex", "recover", "UserPromptSubmit", "previous", turn_id="t1")
    _event(project, "codex", "interrupt", "Interrupt", "previous", turn_id="t1")
    capsys.readouterr()
    assert main(["--workspace", str(project), "--format", "json", "brief"]) == 0
    assert "was interrupted" in capsys.readouterr().out
    subprocess.run(["git", "-C", str(project), "symbolic-ref", "HEAD", "refs/heads/second"], check=True)
    assert main(["--workspace", str(project), "--format", "json", "brief"]) == 0
    assert "was interrupted" not in capsys.readouterr().out


def test_stop_note_handoff_and_task_completion_are_independent(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CODEX_THREAD_ID", "one")
    _event(project, "codex", "recover", "UserPromptSubmit", "one", turn_id="t1")
    token = begin_checkpoint(project, None)
    assert token is not None
    record_checkpoint(token, kind="note")
    _event(project, "codex", "stop", "Stop", "one", turn_id="t1")
    entry, = _state(project).values()
    assert entry.get("outcome") == "stopped"
    assert (entry["note_saved"], entry["handoff_saved"], entry["task_completed"]) == (True, False, False)

    _event(project, "codex", "recover", "UserPromptSubmit", "one", turn_id="t2")
    token = begin_checkpoint(project, None)
    assert token is not None
    record_checkpoint(token, kind="handoff")
    _event(project, "codex", "interrupt", "Interrupt", "one", turn_id="t2")
    entry, = _state(project).values()
    assert entry.get("outcome") == "interrupted"
    assert (entry["note_saved"], entry["handoff_saved"], entry["task_completed"]) == (False, True, False)
    assert _notice(project) is None
    record_checkpoint(token, kind="handoff", completed=True)
    entry, = _state(project).values()
    assert entry["task_completed"] is True


def test_cursor_uses_generation_id_to_ignore_late_stop(project: Path) -> None:
    _event(project, "cursor", "mark", "beforeSubmitPrompt", "one", generation_id="old")
    _event(project, "cursor", "stop", "stop", "one", generation_id="old", status="completed")
    _event(project, "cursor", "mark", "beforeSubmitPrompt", "one", generation_id="current")
    snapshot = _state(project)
    _event(project, "cursor", "stop", "stop", "one", generation_id="old", status="completed")
    _event(project, "cursor", "mark", "beforeSubmitPrompt", "one", generation_id="old")
    assert _state(project) == snapshot
    _event(project, "cursor", "stop", "stop", "one", generation_id="current", status="aborted")
    assert "interrupted" in (_notice(project) or "")


def test_compaction_reminder_is_idempotent_and_is_only_issued(project: Path) -> None:
    _event(project, "codex", "recover", "UserPromptSubmit", "s", turn_id="t")
    _event(project, "codex", "stop", "Stop", "s", turn_id="t")
    _event(project, "codex", "invalidate", "PostCompact", "s", turn_id="compact")
    entry, = _state(project).values()
    assert not entry["issued"]
    first = _event(project, "codex", "recover", "SessionStart", "s", source="compact")
    assert "additionalContext" in first["hookSpecificOutput"]
    snapshot = _state(project)
    _event(project, "codex", "invalidate", "PostCompact", "s", turn_id="compact")
    assert _event(project, "codex", "recover", "SessionStart", "s", source="compact") == {}
    assert _state(project) == snapshot
    entry, = snapshot.values()
    assert entry["issued"] and "retrieved" not in entry and "retained" not in entry


def test_detection_separates_gemini_config_and_antigravity_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    (home / ".gemini").mkdir(parents=True)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr("statelore.installer.shutil.which", lambda _name: None)
    detected = detect_environment(workspace, home=home)
    assert not detected["agents_present"]["antigravity"]
    assert not detected["agents_present"]["gemini"]
    assert detected["recommended_targets"] == ["generic"]

    deeper = home / ".gemini" / "antigravity-cli"
    deeper.mkdir()
    gemini = home / "gemini"
    gemini.touch()
    monkeypatch.setattr("statelore.installer.shutil.which", lambda name: str(gemini) if name == "gemini" else None)
    detected = detect_environment(workspace, home=home)
    assert detected["config_hints"]["antigravity"]
    assert not detected["runtime_on_path"]["antigravity"]
    assert detected["runtime_on_path"]["gemini"]
    assert detected["recommended_targets"] == ["generic"]


def test_detection_uses_cursor_agent_launcher_without_running_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    binary = home / "AppData" / "Local" / "cursor-agent" / "agent.cmd"
    binary.parent.mkdir(parents=True)
    binary.touch()
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setattr("statelore.installer.shutil.which", lambda name: str(binary) if name == "agent" else None)
    detected = detect_environment(workspace, home=home)
    assert detected["runtime_on_path"]["cursor"]
    assert "cursor" in detected["recommended_targets"]
    assert not detected["config_hints"]["cursor"]

    unrelated = home / ".local" / "bin" / "agent"
    unrelated.parent.mkdir(parents=True)
    unrelated.touch()
    monkeypatch.setattr("statelore.installer.shutil.which", lambda name: str(unrelated) if name == "agent" else None)
    detected = detect_environment(workspace, home=home)
    assert not detected["runtime_on_path"]["cursor"]


def test_text_diagnostics_call_configuration_and_launcher_results_hints(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    (project / ".cursor").mkdir()
    agent = project.parent / "gemini"
    agent.touch()
    monkeypatch.setattr("statelore.installer.shutil.which", lambda name: str(agent) if name == "gemini" else None)
    capsys.readouterr()
    for command in ("detect", "doctor"):
        assert main(["--workspace", str(project), command]) == 0
        output = capsys.readouterr().out
        assert "Config hints" in output and "cursor" in output
        assert "PATH launcher hints" in output and "gemini (gemini)" in output
