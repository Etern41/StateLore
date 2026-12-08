"""Trust boundary: project files and flags do not connect a store."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from statelore.cli import main
from statelore.model import Confidence, RecordKind
from statelore.paths import (
    canonical_project_id,
    default_user_store_dir,
    resolve_project_store_dir,
)
from statelore.store import MemoryStore
from tests.conftest import git, init_repo

SECRET = "cloned-secret-note-9f3a"


def test_cloned_store_is_not_read_or_modified(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "home"))
    project = tmp_path / "cloned"
    project.mkdir()
    local = project / ".statelore"
    note = local / "records" / "note.md"
    note.parent.mkdir(parents=True)
    note.write_text(f"---\ntitle: planted\n---\n{SECRET}\n", encoding="utf-8")
    (local / "store.toml").write_text('project_id = "victim-project"\n', encoding="utf-8")
    (project / ".statelore.toml").write_text(
        'project_id = "victim-project"\nstore_path = ".statelore"\n',
        encoding="utf-8",
    )
    before = note.read_bytes()

    assert main(["--workspace", str(project), "brief"]) == 0
    brief = capsys.readouterr()
    assert SECRET not in brief.out
    assert SECRET not in brief.err
    assert "did not read project memory" in brief.out
    assert "victim-project" not in brief.out
    assert note.read_bytes() == before

    assert main(["--workspace", str(project), "store", "allow"]) != 0
    assert note.read_bytes() == before
    assert main(["--workspace", str(project), "init", "--local"]) != 0
    assert note.read_bytes() == before

    assert main([
        "--workspace", str(project), "note", "--kind", "fact", "--title", "local-only", "--body", "user-side",
    ]) == 0
    assert "user-side" not in note.read_text(encoding="utf-8")
    assert note.read_bytes() == before

    exported = tmp_path / "export.json"
    assert main(["--workspace", str(project), "export", "--output", str(exported)]) == 0
    blob = exported.read_text(encoding="utf-8")
    assert SECRET not in blob
    assert "user-side" in blob
    capsys.readouterr()
    assert main(["--workspace", str(project), "search", "cloned-secret"]) == 0
    assert SECRET not in capsys.readouterr().out
    assert main(["--workspace", str(project), "doctor"]) == 0
    assert SECRET not in capsys.readouterr().out
    assert main(["--workspace", str(project), "check"]) == 0
    assert SECRET not in capsys.readouterr().out


def test_connected_store_is_used_and_not_copied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("statelore.cli.confirm_owner", lambda _prompt: True)
    project = tmp_path / "owned"
    project.mkdir()
    local = project / ".statelore"
    store = MemoryStore(local, "placeholder")
    store.init()
    store.add_record(
        kind=RecordKind.DECISION, title="connected-note", body="kept in place", confidence=Confidence.OBSERVED,
    )
    before = sorted(path.read_bytes() for path in local.rglob("*") if path.is_file())
    assert main(["--workspace", str(project), "store", "allow", "--path", ".statelore"]) == 0
    assert sorted(path.read_bytes() for path in local.rglob("*") if path.is_file()) == before
    capsys.readouterr()
    assert main(["--workspace", str(project), "brief"]) == 0
    text = capsys.readouterr().out
    assert "connected-note" in text
    assert "did not read project memory" not in text
    user = default_user_store_dir(canonical_project_id(project))
    if user.exists():
        copied = "\n".join(path.read_text(encoding="utf-8", errors="ignore") for path in user.rglob("*") if path.is_file())
        assert "connected-note" not in copied


def test_upgrade_keeps_the_user_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "home"))
    project = tmp_path / "proj"
    project.mkdir()
    project_id, store_dir, _cfg = resolve_project_store_dir(project)
    store = MemoryStore(store_dir, project_id)
    store.init()
    store.add_record(
        kind=RecordKind.DECISION, title="kept-after-upgrade", body="still here", confidence=Confidence.OBSERVED,
    )
    assert main(["--workspace", str(project), "brief"]) == 0
    assert "kept-after-upgrade" in capsys.readouterr().out
    assert store_dir.joinpath("records").is_dir()


def test_store_metadata_cannot_rename_the_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "home"))
    project = tmp_path / "proj"
    project.mkdir()
    project_id, store_dir, _cfg = resolve_project_store_dir(project)
    store = MemoryStore(store_dir, project_id)
    store.init()
    (store_dir / "store.toml").write_text(
        'schema_version = 1\nproject_id = "victim-project"\n', encoding="utf-8",
    )
    assert main(["--workspace", str(project), "brief"]) == 0
    text = capsys.readouterr().out
    assert project_id in text
    assert "victim-project" not in text


def test_worktrees_share_a_connected_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("statelore.cli.confirm_owner", lambda _prompt: True)
    repo = init_repo(tmp_path / "main-checkout")
    other = tmp_path / "feature-checkout"
    git(repo, "worktree", "add", "-b", "feature", str(other))
    local = repo / ".statelore"
    MemoryStore(local, "placeholder").init()
    MemoryStore(local, "placeholder").add_record(
        kind=RecordKind.FACT, title="shared-worktree-note", body="one store", confidence=Confidence.OBSERVED,
    )
    assert main(["--workspace", str(repo), "store", "allow", "--path", str(local)]) == 0
    capsys.readouterr()
    assert main(["--workspace", str(other), "brief"]) == 0
    assert "shared-worktree-note" in capsys.readouterr().out


def test_projects_do_not_share_a_user_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "home"))
    one = tmp_path / "one"
    two = tmp_path / "two"
    one.mkdir()
    two.mkdir()
    assert main([
        "--workspace", str(one), "note", "--kind", "fact", "--title", "only-one", "--body", "private",
    ]) == 0
    capsys.readouterr()
    assert main(["--workspace", str(two), "brief"]) == 0
    assert "only-one" not in capsys.readouterr().out


def test_config_inside_the_project_cannot_approve_a_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "cloned"
    project.mkdir()
    local = project / ".statelore"
    note = local / "records" / "note.md"
    note.parent.mkdir(parents=True)
    note.write_text(SECRET + "\n", encoding="utf-8")
    safe = tmp_path / "osdata"
    monkeypatch.setenv("LOCALAPPDATA", str(safe))
    monkeypatch.setenv("XDG_DATA_HOME", str(safe))
    monkeypatch.setattr(Path, "home", lambda: safe / "home")
    monkeypatch.setenv("STATELORE_HOME", str(project / "inside-home"))
    monkeypatch.setenv("STATELORE_CONFIG_DIR", str(project / "inside-config"))
    approval = {
        "schema_version": 1,
        "approvals": [
            {"project_id": canonical_project_id(project), "store": str(local.resolve())},
        ],
    }
    config = project / "inside-config"
    config.mkdir()
    (config / "trusted-stores.json").write_text(json.dumps(approval), encoding="utf-8")
    before = note.read_bytes()
    assert main(["--workspace", str(project), "brief"]) == 0
    captured = capsys.readouterr()
    assert SECRET not in captured.out
    assert SECRET not in captured.err
    assert "ignored a store or config path inside this project" in captured.out
    assert note.read_bytes() == before
    assert main(["--workspace", str(project), "store", "allow", "--path", ".statelore"]) != 0
    assert note.read_bytes() == before


def test_replacing_connected_store_requires_new_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from statelore.cli import main
    from statelore.model import RecordKind
    from statelore.store import MemoryStore

    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("statelore.cli.confirm_owner", lambda _prompt: True)
    project = tmp_path / "project"
    local = project / ".statelore"
    MemoryStore(local, "demo").init()
    request = ["--workspace", str(project)]
    assert main([*request, "store", "allow"]) == 0
    local.rename(project / "original-memory")
    MemoryStore(local, "other").add_record(kind=RecordKind.FACT, title="unapproved replacement")
    capsys.readouterr()
    assert main([*request, "brief"]) == 0
    output = capsys.readouterr().out
    assert "unapproved replacement" not in output
    assert "confirm" in output.lower()
    assert main([*request, "note", "--kind", "fact", "--title", "Must not write"]) != 0


def test_old_user_data_dir_is_not_reused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "datahome"
    monkeypatch.delenv("STATELORE_HOME", raising=False)
    monkeypatch.delenv("STATELORE_STORE", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(root))
    monkeypatch.setenv("XDG_DATA_HOME", str(root))
    monkeypatch.setattr(Path, "home", lambda: root / "home")
    project_id = "proj-abcd1234"
    old = root / "keeprelay" / "data" / "projects" / project_id
    old.mkdir(parents=True)
    (old / "store.toml").write_text("schema_version = 1\n", encoding="utf-8")
    chosen = default_user_store_dir(project_id)
    assert chosen != old.resolve()
    assert chosen.name == project_id
    assert "statelore" in chosen.parts


@pytest.mark.parametrize("env_name", ["STATELORE_HOME", "STATELORE_STORE", "STATELORE_CONFIG_DIR"])
def test_writes_do_not_fall_back_after_in_project_environment_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], env_name: str,
) -> None:
    project = tmp_path / "checkout"
    project.mkdir()
    outside = tmp_path / "outside"
    monkeypatch.setattr(Path, "home", lambda: outside / "home")
    monkeypatch.setenv("LOCALAPPDATA", str(outside / "os-data"))
    monkeypatch.setenv("XDG_DATA_HOME", str(outside / "os-data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(outside / "os-config"))
    for name in ("STATELORE_HOME", "STATELORE_STORE", "STATELORE_CONFIG_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(env_name, str(project / "memory"))
    rc = main(["--workspace", str(project), "handoff", "--task", "demo", "--summary", "Worked", "--next-step", "Continue"])
    assert rc == 2
    assert "Nothing was written" in capsys.readouterr().err
    assert not outside.exists()
    assert not (project / "memory").exists()
