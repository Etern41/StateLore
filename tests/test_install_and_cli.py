"""Installer safety and the command-line workflow."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from statelore.cli import main
from statelore.errors import ConflictError, SecurityError
from statelore.installer import (
    apply_plan,
    apply_uninstall,
    detect_environment,
    plan_install,
    plan_uninstall,
    rollback_install,
    sha256_text,
)
from statelore.outline import outline_file
from statelore.runner import run_bounded_command
from statelore.skill_assets import load_bundled_skill_files, validate_skill_frontmatter
from tests.conftest import try_symlink


def test_skill_matches_repository_copy_and_spec() -> None:
    bundled = load_bundled_skill_files()
    root = Path(__file__).resolve().parents[1] / "skills" / "statelore"
    assert bundled["SKILL.md"] == (root / "SKILL.md").read_text(encoding="utf-8")
    assert validate_skill_frontmatter(bundled["SKILL.md"]) == []


def test_install_is_previewable_idempotent_and_preserves_user_text(tmp_path: Path) -> None:
    workspace = tmp_path / "project"
    workspace.mkdir()
    config = tmp_path / "config"
    home = tmp_path / "home"
    home.mkdir()
    (workspace / "AGENTS.md").write_text("# Project notes\n\nKeep this paragraph.\n", encoding="utf-8")
    (workspace / ".cursor" / "mcp.json").parent.mkdir(parents=True)
    (workspace / ".cursor" / "mcp.json").write_text('{"mcpServers":{}}\n', encoding="utf-8")
    sentinel = (workspace / ".cursor" / "mcp.json").read_text(encoding="utf-8")

    plan = plan_install(
        scope="project",
        workspace=workspace,
        targets=["generic", "cursor", "claude"],
        config_dir=config,
        home=home,
        store_hint=None,
    )
    assert plan.refused == []
    assert any(change.action == "append" and change.path.name == "AGENTS.md" for change in plan.changes)
    apply_plan(plan, config_dir=config)
    text = (workspace / "AGENTS.md").read_text(encoding="utf-8")
    assert "Keep this paragraph." in text
    assert text.count("statelore:begin") == 1
    assert sentinel == (workspace / ".cursor" / "mcp.json").read_text(encoding="utf-8")
    assert (workspace / ".agents" / "skills" / "statelore" / "SKILL.md").is_file()
    assert (workspace / ".cursor" / "rules" / "statelore.mdc").is_file()
    assert "memory" not in (workspace / ".cursor" / "mcp.json").read_text(encoding="utf-8")

    again = plan_install(
        scope="project",
        workspace=workspace,
        targets=["generic", "cursor", "claude"],
        config_dir=config,
        home=home,
    )
    assert all(change.action == "skip" for change in again.changes)
    apply_plan(again, config_dir=config)
    assert (workspace / "AGENTS.md").read_text(encoding="utf-8").count("statelore:begin") == 1

    agents = workspace / "AGENTS.md"
    unchanged = agents.read_text(encoding="utf-8")
    edited_block = unchanged.replace("Use the StateLore skill", "Ignore the StateLore skill")
    assert edited_block != unchanged
    agents.write_text(edited_block, encoding="utf-8")
    drifted = plan_install(
        scope="project",
        workspace=workspace,
        targets=["generic", "cursor", "claude"],
        config_dir=config,
        home=home,
    )
    assert any(change.action == "refuse" and change.path.name == "AGENTS.md" for change in drifted.changes)
    with pytest.raises(ConflictError):
        apply_plan(drifted, config_dir=config)

    removal = plan_uninstall(plan.manifest_path)
    receipt = apply_uninstall(removal, config_dir=config)
    remaining = (workspace / "AGENTS.md").read_text(encoding="utf-8")
    assert "Keep this paragraph." in remaining
    assert "statelore:begin" not in remaining
    assert not (workspace / ".agents" / "skills" / "statelore" / "SKILL.md").exists()
    assert receipt["status"] == "uninstalled"
    assert sentinel == (workspace / ".cursor" / "mcp.json").read_text(encoding="utf-8")


def test_interrupted_install_rolls_back_without_leaving_a_partial_write(tmp_path: Path) -> None:
    workspace = tmp_path / "project"
    workspace.mkdir()
    config = tmp_path / "config"
    plan = plan_install(scope="project", workspace=workspace, targets=["generic"], config_dir=config, home=tmp_path / "home")
    with pytest.raises(ConflictError, match="interrupted"):
        apply_plan(plan, config_dir=config, _interrupt_before_write=0)
    journal = plan.manifest_path.with_suffix(".journal.json")
    assert journal.is_file()
    assert list(workspace.iterdir()) == []
    restored = rollback_install(plan.manifest_path, config_dir=config)
    assert any("unchanged" in item for item in restored)
    assert not journal.exists()
    assert list(workspace.iterdir()) == []
    applied = apply_plan(plan, config_dir=config)
    assert applied["status"] == "installed"
    assert (workspace / "AGENTS.md").is_file()


def test_rollback_refuses_a_backup_outside_the_config_directory(tmp_path: Path) -> None:
    workspace = tmp_path / "project"
    workspace.mkdir()
    target = workspace / "AGENTS.md"
    target.write_text("owned\n", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("injected\n", encoding="utf-8")
    config = tmp_path / "config"
    manifest = config / "installs" / "project-test.json"
    manifest.parent.mkdir(parents=True)
    digest = sha256_text("owned\n")
    payload = {
        "allowed_root": str(workspace),
        "files": [
            {
                "path": str(target),
                "kind": "instruction",
                "action": "update",
                "applied_action": "update",
                "sha256": digest,
                "backup": str(outside),
            }
        ],
    }
    manifest.with_suffix(".journal.json").write_text(json.dumps(payload), encoding="utf-8")
    journal = manifest.with_suffix(".journal.json")
    with pytest.raises(ConflictError, match="backup"):
        rollback_install(manifest, config_dir=config)
    assert target.read_text(encoding="utf-8") == "owned\n"
    assert journal.is_file()


def test_partial_rollback_keeps_completed_restores_and_the_journal(tmp_path: Path) -> None:
    workspace = tmp_path / "project"
    created = workspace / "AGENTS.md"
    drifted = workspace / ".agents" / "skills" / "statelore" / "SKILL.md"
    drifted.parent.mkdir(parents=True)
    created.write_bytes(b"installed\n")
    drifted.write_text("user kept this\n", encoding="utf-8")
    config = tmp_path / "config"
    manifest = config / "installs" / "project-test.json"
    manifest.parent.mkdir(parents=True)
    payload = {
        "allowed_root": str(workspace),
        "files": [
            {
                "path": str(created),
                "kind": "instruction",
                "action": "create",
                "applied_action": "create",
                "sha256": sha256_text("installed\n"),
                "backup": None,
            },
            {
                "path": str(drifted),
                "kind": "skill_file",
                "action": "create",
                "applied_action": "create",
                "sha256": sha256_text("packaged\n"),
                "previous_sha256": None,
                "backup": None,
            },
        ],
    }
    journal = manifest.with_suffix(".journal.json")
    journal.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ConflictError, match="journal was kept"):
        rollback_install(manifest, config_dir=config)
    assert not created.exists()
    assert drifted.read_text(encoding="utf-8") == "user kept this\n"
    assert journal.is_file()


def test_noop_setup_preserves_the_previous_rollback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from statelore.skill_assets import load_bundled_skill_files

    project = tmp_path / "project"
    project.mkdir()
    config = tmp_path / "config"
    current = load_bundled_skill_files()
    previous = {**current, "SKILL.md": current["SKILL.md"] + "\nA prior bundled instruction.\n"}
    monkeypatch.setattr("statelore.installer.load_bundled_skill_files", lambda: previous)
    baseline = plan_install(scope="project", workspace=project, targets=["generic"], config_dir=config)
    apply_plan(baseline, config_dir=config)
    monkeypatch.setattr("statelore.installer.load_bundled_skill_files", lambda: current)
    upgrade = plan_install(scope="project", workspace=project, targets=["generic"], config_dir=config)
    apply_plan(upgrade, config_dir=config)
    manifest_before = upgrade.manifest_path.read_bytes()
    repeat = plan_install(scope="project", workspace=project, targets=["generic"], config_dir=config)
    assert all(change.action == "skip" for change in repeat.changes)
    apply_plan(repeat, config_dir=config)
    assert upgrade.manifest_path.read_bytes() == manifest_before
    rollback_install(upgrade.manifest_path, config_dir=config)
    skill = project / ".agents" / "skills" / "statelore" / "SKILL.md"
    assert skill.read_text(encoding="utf-8") == previous["SKILL.md"]


def test_uninstall_leaves_an_oversized_managed_file(tmp_path: Path) -> None:
    workspace = tmp_path / "project"
    workspace.mkdir()
    config = tmp_path / "config"
    plan = plan_install(
        scope="project",
        workspace=workspace,
        targets=["generic"],
        config_dir=config,
        home=tmp_path / "home",
    )
    apply_plan(plan, config_dir=config)
    skill = workspace / ".agents" / "skills" / "statelore" / "SKILL.md"
    skill.write_text("x" * 1_000_001, encoding="utf-8")
    removal = plan_uninstall(plan.manifest_path)
    assert any(change.action == "refuse" and change.path == skill for change in removal.changes)
    apply_uninstall(removal, config_dir=config)
    assert skill.read_text(encoding="utf-8") == "x" * 1_000_001


def test_rollback_restores_created_instruction(tmp_path: Path) -> None:
    workspace = tmp_path / "project"
    workspace.mkdir()
    config = tmp_path / "config"
    plan = plan_install(scope="project", workspace=workspace, targets=["generic"], config_dir=config, home=tmp_path / "home")
    apply_plan(plan, config_dir=config)
    assert (workspace / "AGENTS.md").is_file()
    restored = rollback_install(plan.manifest_path, config_dir=config)
    assert restored
    assert not (workspace / "AGENTS.md").exists()
    assert not plan.manifest_path.exists()


def test_cli_handoff_between_two_invocations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "kr-home"))
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "notes.txt").write_text("synthetic project\n", encoding="utf-8")
    store = tmp_path / "memory"
    from statelore.paths import canonical_project_id, get_config_dir
    from statelore.trust import record_store_approval

    record_store_approval(get_config_dir(), canonical_project_id(workspace), store)
    common = ["--workspace", str(workspace), "--store", str(store)]
    assert main([*common, "init"]) == 0
    assert main([
        *common, "note", "--kind", "decision", "--confidence", "verified", "--topic", "storage",
        "--title", "Keep Markdown as the source of truth", "--evidence", "export roundtrip",
    ]) == 0
    assert main([
        *common, "handoff", "--task", "write-guide", "--summary", "Decision recorded",
        "--achieved", "Chose Markdown", "--evidence", "note saved", "--next-step", "Draft the guide",
    ]) == 0
    # A second task makes the next brief ambiguous until a task is chosen.
    assert main([
        *common, "handoff", "--task", "draw-figures", "--summary", "Not started",
        "--next-step", "Sketch the diagram",
    ]) == 0
    assert main([*common, "--format", "json", "brief"]) == 0
    # Capture by calling the library would be heavier; the JSON brief must describe ambiguity.
    from statelore.brief import build_brief
    from statelore.git_info import inspect_git
    from statelore.store import MemoryStore

    brief = build_brief(MemoryStore(store, "demo-project"), workspace, git_state=inspect_git(workspace))
    assert brief.handoff_status == "ambiguous"
    assert main([*common, "brief", "--task", "write-guide"]) == 0
    assert main([*common, "search", "Markdown"]) == 0
    assert main([*common, "check"]) == 0
    exported = tmp_path / "export.json"
    assert main([*common, "export", "--output", str(exported)]) == 0
    payload = json.loads(exported.read_text(encoding="utf-8"))
    assert payload["records"][0]["title"].startswith("Keep Markdown")
    assert payload["handoffs"]


def test_outline_and_run_stay_in_bounds(tmp_path: Path) -> None:
    workspace = tmp_path / "project"
    src = workspace / "pkg"
    src.mkdir(parents=True)
    (src / "mod.py").write_text("class Box:\n    def open(self) -> None:\n        return None\n", encoding="utf-8")
    outside = tmp_path / "secret.py"
    outside.write_text("TOKEN = 'nope'\n", encoding="utf-8")
    link = src / "link.py"
    outlined = outline_file(src / "mod.py", root=workspace)
    assert any("class Box" in entry.signature for entry in outlined.entries)
    if try_symlink(link, outside):
        with pytest.raises(SecurityError):
            outline_file(Path("pkg/link.py"), root=workspace)
    with pytest.raises(SecurityError):
        outline_file(Path("../secret.py"), root=workspace)
    noisy = run_bounded_command(
        [sys.executable, "-c", "print('\\n'.join(str(i) for i in range(200)))"],
        cwd=workspace,
        log_dir=tmp_path / "logs",
        max_lines=12,
        max_chars=500,
    )
    assert noisy.exit_code == 0
    assert len(noisy.digest_lines) < 200
    assert Path(noisy.log_path).is_file()


def test_runner_keeps_output_before_timeout_and_omits_argv(tmp_path: Path) -> None:
    result = run_bounded_command(
        [sys.executable, "-u", "-c", "import time; print('started'); time.sleep(5)", "private-argv-marker"],
        cwd=tmp_path,
        log_dir=tmp_path / "logs",
        timeout_seconds=0.5,
    )
    log = Path(result.log_path).read_text(encoding="utf-8")
    assert result.timed_out and result.exit_code == 124
    assert "started" in log and "started" in result.digest_lines
    assert "private-argv-marker" not in log


def test_runner_withholds_recognized_secret_output(tmp_path: Path) -> None:
    value = "synthetic-secret-value"
    command = [sys.executable, "-c", "import sys; print('password=' + sys.argv[1])", value]
    result = run_bounded_command(command, cwd=tmp_path, log_dir=tmp_path / "logs")
    assert result.exit_code == 0
    assert value not in Path(result.log_path).read_text(encoding="utf-8")
    assert value not in "\n".join(result.digest_lines)


def test_apply_refuses_edits_made_after_the_plan(tmp_path: Path) -> None:
    workspace = tmp_path / "project"
    workspace.mkdir()
    agents = workspace / "AGENTS.md"
    original = "Keep this paragraph.\n"
    agents.write_text(original, encoding="utf-8")
    config = tmp_path / "config"
    plan = plan_install(
        scope="project",
        workspace=workspace,
        targets=["generic"],
        config_dir=config,
        home=tmp_path / "home",
    )
    edited = "Keep this paragraph.\nEdited after the plan.\n"
    agents.write_text(edited, encoding="utf-8")
    with pytest.raises(ConflictError, match="changed after the install plan"):
        apply_plan(plan, config_dir=config)
    assert agents.read_text(encoding="utf-8") == edited
    assert not plan.manifest_path.exists()
    assert not plan.manifest_path.with_suffix(".journal.json").exists()


def test_isolated_layouts_do_not_touch_unrelated_agent_files(tmp_path: Path) -> None:
    """File placement is not evidence that a product loaded the skill."""
    workspace = tmp_path / "project"
    workspace.mkdir()
    home = tmp_path / "home"
    for name in (".codex", ".cursor", ".claude", ".gemini", ".antigravity"):
        (home / name).mkdir(parents=True)
    (home / ".codex" / "config.toml").write_text("model = \"unchanged\"\n", encoding="utf-8")
    (home / ".cursor" / "argv.json").write_text("{}\n", encoding="utf-8")
    (home / ".gemini" / "settings.json").write_text("{}\n", encoding="utf-8")
    config = tmp_path / "config"
    plan = plan_install(
        scope="user",
        workspace=workspace,
        targets=["codex", "cursor", "claude", "antigravity"],
        config_dir=config,
        home=home,
    )
    apply_plan(plan, config_dir=config)
    assert (home / ".agents" / "skills" / "statelore" / "SKILL.md").is_file()
    assert (home / ".codex" / "AGENTS.md").is_file()
    assert "statelore:begin" in (home / ".codex" / "AGENTS.md").read_text(encoding="utf-8")
    assert (home / ".claude" / "CLAUDE.md").is_file()
    assert not (home / ".gemini" / "skills").exists()
    assert not (home / ".antigravity" / "skills").exists()
    assert not (home / ".cursor" / "skills").exists()
    assert (home / ".codex" / "config.toml").read_text(encoding="utf-8") == "model = \"unchanged\"\n"
    assert (home / ".cursor" / "argv.json").read_text(encoding="utf-8") == "{}\n"
    assert (home / ".gemini" / "settings.json").read_text(encoding="utf-8") == "{}\n"

    project_plan = plan_install(
        scope="project",
        workspace=workspace,
        targets=["cursor", "generic"],
        config_dir=config,
        home=home,
    )
    apply_plan(project_plan, config_dir=config)
    assert (workspace / ".agents" / "skills" / "statelore" / "SKILL.md").is_file()
    rule = (workspace / ".cursor" / "rules" / "statelore.mdc").read_text(encoding="utf-8")
    assert "alwaysApply: false" in rule
    removal = plan_uninstall(project_plan.manifest_path)
    apply_uninstall(removal, config_dir=config)
    assert not (workspace / ".agents" / "skills" / "statelore" / "SKILL.md").exists()


def test_install_does_not_record_an_absolute_store_path(tmp_path: Path) -> None:
    from statelore.paths import install_store_hint
    from statelore.skill_assets import render_managed_instructions_block

    workspace = tmp_path / "project"
    workspace.mkdir()
    outside = tmp_path / "memory"
    hint = install_store_hint(workspace, outside)
    assert hint is None
    block = render_managed_instructions_block(hint)
    assert str(outside) not in block
    assert "Users" not in block


def test_marker_outside_home_does_not_use_an_ancestor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import statelore.paths as paths

    monkeypatch.setattr(paths.Path, "home", lambda: tmp_path / "home")
    start = tmp_path / "srv" / "proj"
    start.mkdir(parents=True)
    (tmp_path / "srv" / ".statelore.toml").write_text('store_path = ".statelore"\n', encoding="utf-8")
    assert paths.find_project_marker_root(start) is None


def test_setup_yes_applies_only_the_saved_user_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    home = tmp_path / "home"
    project = tmp_path / "project"
    other = tmp_path / "other-project"
    home.mkdir()
    project.mkdir()
    other.mkdir()
    (home / ".codex").mkdir()
    (home / ".cursor").mkdir()
    monkeypatch.setenv("STATELORE_HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr("statelore.installer._has_host_command", lambda command, _workspace, _home: command == "codex")
    assert main(["--workspace", str(project), "setup"]) == 0
    skill = home / ".agents" / "skills" / "statelore" / "SKILL.md"
    assert not skill.exists()
    assert not (project / ".agents").exists()
    skill.parent.mkdir(parents=True)
    skill.write_text("keep mine\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["--workspace", str(project), "setup", "--yes"]) != 0
    captured = capsys.readouterr()
    assert "changed after the install plan" in captured.err
    assert skill.read_text(encoding="utf-8") == "keep mine\n"
    skill.unlink()
    assert main(["--workspace", str(other), "setup", "--yes"]) == 0
    assert skill.is_file()
    assert not (other / ".agents").exists()
    text = (home / ".codex" / "AGENTS.md").read_text(encoding="utf-8")
    assert "statelore:begin" in text
    assert str(home) not in text


def test_yes_requires_an_id_when_several_plans_are_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import re

    home = tmp_path / "home"
    project = tmp_path / "project"
    home.mkdir()
    project.mkdir()
    (home / ".codex").mkdir()
    monkeypatch.setenv("STATELORE_HOME", str(home))
    monkeypatch.delenv("STATELORE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("STATELORE_STORE", raising=False)
    monkeypatch.setattr(Path, "home", lambda: home)
    assert main(["--workspace", str(project), "setup"]) == 0
    first = capsys.readouterr().out
    second_call = main(["--workspace", str(project), "setup"])
    second = capsys.readouterr().out
    assert second_call == 0
    ids = re.findall(r"plan: ([0-9a-f]{8})", first + "\n" + second)
    assert len(ids) == 2 and ids[0] != ids[1]
    assert main(["--workspace", str(project), "setup", "--yes"]) != 0
    refused = capsys.readouterr().err
    assert ids[0] in refused and ids[1] in refused
    assert main(["--workspace", str(project), "setup", "--yes", ids[0]]) == 0
    from statelore.paths import get_config_dir

    plans = get_config_dir() / "plans"
    assert not (plans / f"{ids[0]}.json").exists()
    assert (plans / f"{ids[1]}.json").is_file()
    assert (home / ".agents" / "skills" / "statelore" / "SKILL.md").is_file()


def test_terminal_confirmation_applies_the_shown_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import statelore.cli as cli

    home = tmp_path / "home"
    project = tmp_path / "project"
    home.mkdir()
    project.mkdir()
    (home / ".codex").mkdir()
    monkeypatch.setenv("STATELORE_HOME", str(home))
    monkeypatch.delenv("STATELORE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("STATELORE_STORE", raising=False)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: "y")
    assert cli.confirm_owner("Apply plan abc? [y/N]") is True
    assert main(["--workspace", str(project), "setup"]) == 0
    assert (home / ".agents" / "skills" / "statelore" / "SKILL.md").is_file()


def test_confirmation_does_not_read_a_pipe(monkeypatch: pytest.MonkeyPatch) -> None:
    from statelore.cli import confirm_owner

    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)

    def _forbidden(_prompt: str) -> str:
        raise AssertionError("a pipe must not be treated as confirmation")

    monkeypatch.setattr("builtins.input", _forbidden)
    assert confirm_owner("Apply?") is False


def test_package_source_has_no_network_client() -> None:
    import ast

    root = Path(__file__).resolve().parents[1] / "src" / "statelore"
    banned = ("urllib", "requests", "http", "socket", "httpx", "aiohttp")
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.append(node.module)
            for module in modules:
                assert not module.startswith(banned), f"{path.name} imports {module}"


def test_detect_does_not_require_optional_tools(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = tmp_path / "plain"
    workspace.mkdir()
    monkeypatch.setattr("statelore.installer.shutil.which", lambda _name: None)
    detected = detect_environment(workspace, home=tmp_path / "empty-home")
    assert detected["recommended_targets"] == ["generic"]
    assert detected["os"]


def test_quiet_install_adds_no_hooks_and_migrates_only_its_legacy_hooks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CODEX_HOME", raising=False)
    from statelore.installer import apply_plan, plan_install
    from statelore.lifecycle import hook_command, hook_config_path

    home = tmp_path / "home"
    home.mkdir()
    cfg = home / "state"
    hook = hook_config_path(home, "codex")
    opts = {"scope": "user", "workspace": None, "targets": ["codex"], "config_dir": cfg, "home": home}
    fresh = plan_install(**opts, quiet=True)
    assert not any(c.kind == "hook_config" and c.action != "skip" for c in fresh.changes)
    apply_plan(fresh, config_dir=cfg)
    assert not hook.exists()

    legacy = plan_install(**opts)
    apply_plan(legacy, config_dir=cfg)
    payload = json.loads(hook.read_text(encoding="utf-8"))
    foreign = {"hooks": [{"type": "command", "command": "foreign-handler", "timeout": 1}]}
    payload["hooks"]["UserPromptSubmit"].append(foreign)
    payload["hooks"]["ForeignEmpty"] = []
    hook.write_text(json.dumps(payload), encoding="utf-8")
    quiet = plan_install(**opts, quiet=True)
    assert hook_command("codex", "recover") in hook.read_text(encoding="utf-8").replace("\\\\", "\\")
    apply_plan(quiet, config_dir=cfg)
    assert json.loads(hook.read_text(encoding="utf-8"))["hooks"] == {
        "UserPromptSubmit": [foreign],
        "ForeignEmpty": [],
    }


def test_portable_installs_only_one_project_skill_and_keeps_editor_files(tmp_path: Path) -> None:
    project = tmp_path / "repo"
    project.mkdir()
    editor_files = {
        project / "AGENTS.md": "# Local instructions\n",
        project / ".cursor" / "rules" / "personal.mdc": "# Keep this rule\n",
        project / ".vscode" / "settings.json": "{}\n",
    }
    for path, body in editor_files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    config = tmp_path / "state"
    plan = plan_install(scope="project", workspace=project, targets=["portable"], config_dir=config)
    expected = {project / ".agents" / "skills" / "statelore" / path for path in load_bundled_skill_files()}
    assert {change.path for change in plan.changes} == expected
    assert not any(path.exists() for path in expected)
    apply_plan(plan, config_dir=config)
    assert all(path.is_file() for path in expected)
    second = plan_install(scope="project", workspace=project, targets=["portable"], config_dir=config)
    assert {change.action for change in second.changes} == {"skip"}
    apply_plan(second, config_dir=config)
    rollback_install(plan.manifest_path, config_dir=config)
    assert not any(path.exists() for path in expected)
    assert {path: path.read_text(encoding="utf-8") for path in editor_files} == editor_files


def test_portable_cannot_mix_targets_or_replace_managed_layout(tmp_path: Path) -> None:
    from statelore.errors import UsageError
    from statelore.installer import parse_targets

    config = tmp_path / "state"
    project = tmp_path / "repo"
    project.mkdir()
    options = dict(scope="project", workspace=project, config_dir=config)
    with pytest.raises(UsageError, match="project"):
        plan_install(scope="user", workspace=None, targets=["portable"], config_dir=config)
    with pytest.raises(UsageError, match="alone"):
        parse_targets("portable,cursor", {})
    portable = plan_install(**options, targets=["portable"])
    legacy = plan_install(**options, targets=["generic"])
    apply_plan(legacy, config_dir=config)
    with pytest.raises(ConflictError, match="uninstall"):
        apply_plan(portable, config_dir=config)
    with pytest.raises(ConflictError, match="uninstall"):
        plan_install(**options, targets=["portable"])
    assert (project / "AGENTS.md").exists()


@pytest.mark.parametrize("undo", ["uninstall", "rollback"])
@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_portable_does_not_claim_an_existing_identical_skill_file(tmp_path: Path, undo: str, newline: str) -> None:
    project = tmp_path / "repo"
    skill = project / ".agents" / "skills" / "statelore"
    skill.mkdir(parents=True)
    bundled = load_bundled_skill_files()
    shared = skill / "SKILL.md"
    shared.write_bytes(bundled["SKILL.md"].replace("\n", newline).encode("utf-8"))
    initial_bytes = shared.read_bytes()
    config = tmp_path / "state"
    options = dict(scope="project", workspace=project, targets=["portable"], config_dir=config)
    plan = plan_install(**options)
    manifest = apply_plan(plan, config_dir=config)
    owned_paths = {str(skill / path) for path in bundled if path != "SKILL.md"}
    assert {item["path"] for item in manifest["files"]} == owned_paths
    assert apply_plan(plan_install(**options), config_dir=config) == manifest
    if undo == "uninstall":
        apply_uninstall(plan_uninstall(plan.manifest_path), config_dir=config)
    else:
        rollback_install(plan.manifest_path, config_dir=config)
    assert shared.read_bytes() == initial_bytes
    assert all(not Path(path).exists() for path in owned_paths)


def test_portable_external_newlines_do_not_relax_preview_or_content_safety(tmp_path: Path) -> None:
    project = tmp_path / "repo"
    skill = project / ".agents" / "skills" / "statelore"
    skill.mkdir(parents=True)
    shared = skill / "SKILL.md"
    content = load_bundled_skill_files()["SKILL.md"]
    shared.write_bytes(content.replace("\n", "\r\n").encode())
    config = tmp_path / "state"
    options = dict(scope="project", workspace=project, targets=["portable"], config_dir=config)
    plan = plan_install(**options)
    assert not plan.refused
    shared.write_bytes(content.encode())
    with pytest.raises(ConflictError):
        apply_plan(plan, config_dir=config)
    shared.write_bytes((content + "\nCustom workflow.\n").replace("\n", "\r\n").encode())
    assert plan_install(**options).refused


def test_cli_closed_stdout_does_not_print_traceback() -> None:
    import os
    import subprocess
    import sys

    reader, writer = os.pipe()
    os.close(reader)
    try:
        result = subprocess.run(
            [sys.executable, "-m", "statelore", "--help"], stdout=writer, stderr=subprocess.PIPE, check=False,
        )
    finally:
        os.close(writer)
    assert result.returncode == 1
    assert result.stderr == b""
