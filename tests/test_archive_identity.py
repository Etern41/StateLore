"""Archive selection is consistent across readers, writers, and export."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from statelore.brief import build_brief
from statelore.cli import main
from statelore.errors import ConflictError, MalformedRecordError, NotFoundError, SecurityError, StoreError
from statelore.model import HandoffStatus, KnowledgeRecord, RecordKind, RecordStatus
from statelore.paths import canonical_project_id, compute_checkout_id, default_user_store_dir
from statelore.safe_fs import store_lock
from statelore.store import MemoryStore
from statelore.transactions import MarkdownChange


def test_archived_record_with_uppercase_name_has_one_identity(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    record = store.add_record(kind=RecordKind.FACT, title="Old contract", record_id="rec-old")
    archived = store.archive_item(record.id)
    alternate = archived.rename(archived.with_suffix(".tmp")).rename(archived.with_name("REC-OLD.MD"))
    original = alternate.read_bytes()

    assert store.get_item("REC-OLD").status == RecordStatus.ARCHIVED
    assert not store.search_records(query="Old contract")
    assert [row.status for row, _ in store.search_records(query="rec-old", include_archived=True)] == [RecordStatus.ARCHIVED]
    bundle = json.loads(store.export_bundle(tmp_path / "out.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in bundle["archived_records"]] == [record.id]
    directory = store.export_bundle(tmp_path / "backup", fmt="markdown-dir")
    assert (directory / "archive" / "records" / alternate.name).read_bytes() == original

    store.archive_item(record.id, reason="Invalid contract", retract=True)
    assert store.get_item(record.id).status == RecordStatus.RETRACTED
    store.delete_item(record.id)
    assert not alternate.exists()
    with pytest.raises(NotFoundError):
        store.get_item(record.id)


@pytest.mark.parametrize("action", ["archive", "retract", "delete"])
def test_conflicting_live_and_archive_bytes_are_preserved(tmp_path: Path, action: str) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    record = store.add_record(kind=RecordKind.FACT, title="Conflicting live copy", record_id="rec-twin")
    assert record.file_path is not None
    live = record.file_path
    original = live.read_bytes()
    archived = store.archive_item(record.id, retract=True)
    historical = archived.read_bytes().replace(b"Conflicting live copy", b"Historical copy")
    archived.write_bytes(historical)
    live.write_bytes(original)
    selected = store.get_item(record.id)
    assert isinstance(selected, KnowledgeRecord) and selected.title == "Historical copy"

    with pytest.raises(ConflictError):
        if action == "delete":
            store.delete_item(record.id)
        else:
            store.archive_item(record.id, retract=action == "retract")

    assert live.read_bytes() == original
    assert archived.read_bytes() == historical


def test_corrupt_archive_never_exports_or_exposes_live_twin(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    record = store.add_record(kind=RecordKind.FACT, title="Withdrawn fact", record_id="rec-withdrawn")
    assert record.file_path is not None
    live = record.file_path
    original = live.read_bytes()
    archived = store.archive_item(record.id, retract=True)
    archived = archived.rename(archived.with_suffix(".tmp")).rename(archived.with_suffix(".MD"))
    archived.write_bytes(b"corrupt synthetic archival copy")
    live.write_bytes(original)

    assert not build_brief(store, tmp_path).active_records
    assert not store.search_records(query="Withdrawn fact", include_archived=True)
    with pytest.raises(MalformedRecordError):
        store.get_item(record.id)
    report = json.loads(store.export_bundle(tmp_path / "out.json").read_text(encoding="utf-8"))
    assert not report["records"] and not report["archived_records"] and report["load_errors"]
    output = tmp_path / "backup"
    with pytest.raises(ConflictError):
        store.export_bundle(output, fmt="markdown-dir")
    assert not output.exists()
    assert live.read_bytes() == original
    assert archived.read_bytes() == b"corrupt synthetic archival copy"


def test_corrupt_successor_cannot_reactivate_legacy_predecessor(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    prior = store.add_record(kind=RecordKind.FACT, title="Old contract", record_id="rec-old")
    assert prior.file_path is not None
    original = prior.file_path.read_bytes()
    successor = store.add_record(kind=RecordKind.FACT, title="Replacement contract", supersedes=[prior.id])
    archive_path = store.archive_item(successor.id, retract=True)
    prior.file_path.write_bytes(original)  # Legacy predecessor that was never retired on disk.
    assert not store.search_records(query="Old contract")

    archive_path.write_text("Incomplete archived record", encoding="utf-8")
    assert not store.search_records(query="Old contract")
    result = build_brief(store, tmp_path)
    assert not result.active_records
    assert any("archive history is uncertain" in error.error for error in result.load_errors)
    with pytest.raises(ConflictError, match="archive history"):
        store.get_item(prior.id)
    report = json.loads(store.export_bundle(tmp_path / "out.json").read_text(encoding="utf-8"))
    assert not report["records"] and report["load_errors"]
    assert prior.file_path.read_bytes() == original


def test_explicit_get_reports_legacy_predecessor_as_superseded(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    prior = store.add_record(kind=RecordKind.FACT, title="Old contract", record_id="rec-old")
    assert prior.file_path is not None
    original = prior.file_path.read_bytes()
    successor = store.add_record(kind=RecordKind.FACT, title="Replacement contract", supersedes=[prior.id])
    store.archive_item(successor.id, retract=True)
    prior.file_path.write_bytes(original)
    assert store.get_item(prior.id).status == RecordStatus.SUPERSEDED


def test_archived_handoff_is_hidden_and_ambiguity_is_reported(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    handoff = store.add_handoff(
        task="demo", summary="Old checkpoint", next_step="Obsolete step", checkout_id=compute_checkout_id(tmp_path),
    )
    assert handoff.file_path is not None
    live = handoff.file_path
    original = live.read_bytes()
    archived = store.archive_item(handoff.id)
    archived = archived.rename(archived.with_suffix(".tmp")).rename(archived.with_suffix(".MD"))
    live.write_bytes(original)

    assert store.get_item(handoff.id).status == HandoffStatus.ARCHIVED
    assert build_brief(store, tmp_path).matched_handoff is None
    report = json.loads(store.export_bundle(tmp_path / "out.json").read_text(encoding="utf-8"))
    assert not report["handoffs"] and [row["id"] for row in report["archived_handoffs"]] == [handoff.id]

    collision = store.archive_records_dir / f"{handoff.id}.md"
    collision.write_bytes(b"ambiguous archived record")
    with pytest.raises(ConflictError):
        store.get_item(handoff.id)
    with pytest.raises(ConflictError):
        store.delete_item(handoff.id)
    snapshot = store.load_snapshot(include_archived=True)
    assert not snapshot.handoffs and not snapshot.archived_handoffs and snapshot.errors
    assert live.read_bytes() == original
    assert collision.read_bytes() == b"ambiguous archived record"


def test_case_distinct_archive_files_reserve_the_same_identity(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    record = store.add_record(kind=RecordKind.FACT, title="Canonical past", record_id="rec-collision")
    archived = store.archive_item(record.id)
    alternate = archived.with_suffix(".MD")
    with pytest.raises(ConflictError):
        store.add_record(kind=RecordKind.FACT, title="Identity cannot be reused", record_id="REC-COLLISION")
    if alternate.exists():
        pytest.skip("Filesystem cannot hold case-distinct names in one directory")
    alternate.write_bytes(archived.read_bytes().replace(b"Canonical past", b"Competing past"))

    assert not store.search_records(query="rec-collision", include_archived=True)
    with pytest.raises(ConflictError):
        store.get_item(record.id)
    with pytest.raises(ConflictError):
        store.archive_item(record.id)
    assert b"Canonical past" in archived.read_bytes()
    assert b"Competing past" in alternate.read_bytes()


def test_nonregular_archive_slot_cannot_restore_an_active_record(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    record = store.add_record(kind=RecordKind.FACT, title="Withdrawn contract")
    assert record.file_path is not None
    original = record.file_path.read_bytes()
    archived = store.archive_item(record.id, retract=True)
    archived.unlink()
    archived.with_suffix(".MD").mkdir()
    record.file_path.write_bytes(original)

    assert not store.search_records(query=record.id, include_archived=True)
    with pytest.raises(SecurityError):
        store.get_item(record.id)
    with pytest.raises(ConflictError):
        store.delete_item(record.id)
    assert record.file_path.read_bytes() == original


def test_aliased_journal_paths_are_rejected_before_publication(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    store.init()
    canonical = store.records_dir / "rec-alias.md"
    variant = store.records_dir / "REC-ALIAS.MD"
    changes = [MarkdownChange(canonical, "first"), MarkdownChange(variant, "second")]

    with store_lock(store.root), pytest.raises(ConflictError, match="multiple edits"):
        store._journal.commit_locked(changes)

    assert not canonical.exists() and not variant.exists()
    assert not store._journal.marker.exists()


def test_recovery_reuses_actual_archive_name_after_interruption(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    record = store.add_record(kind=RecordKind.FACT, title="Withdrawn archive")
    archived = store.archive_item(record.id, retract=True)
    alternate = archived.rename(archived.with_suffix(".tmp")).rename(archived.with_suffix(".MD"))
    unlink = Path.unlink

    def interrupt(path: Path, missing_ok: bool = False) -> None:
        if path.name == alternate.name:
            raise OSError("simulated failure before removing physical archive alias")
        unlink(path, missing_ok=missing_ok)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", interrupt)
        with pytest.raises(StoreError, match="simulated failure"):
            store.delete_item(record.id)

    assert alternate.exists()
    restarted = MemoryStore(store.root, store.project_id)
    with pytest.raises(NotFoundError):
        restarted.get_item(record.id)
    assert not alternate.exists()


def test_cli_read_and_mutation_paths_respect_the_archive_registry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "operator"))
    monkeypatch.delenv("STATELORE_STORE", raising=False)
    monkeypatch.delenv("STATELORE_CONFIG_DIR", raising=False)
    project = tmp_path / "project"
    project.mkdir()
    project_id = canonical_project_id(project)
    store = MemoryStore(default_user_store_dir(project_id), project_id)
    record = store.add_record(kind=RecordKind.FACT, title="Withdrawn CLI sample", record_id="rec-withdrawn")
    assert record.file_path is not None
    original = record.file_path.read_bytes()
    archived = store.archive_item(record.id, retract=True)
    archived = archived.rename(archived.with_suffix(".tmp")).rename(archived.with_suffix(".MD"))
    record.file_path.write_bytes(original)
    request = ["--workspace", str(project), "--format", "json"]

    assert main([*request, "brief"]) == 0
    assert "Withdrawn CLI sample" not in capsys.readouterr().out
    assert main([*request, "search", record.id]) == 0
    assert not json.loads(capsys.readouterr().out)["matches"]
    assert main([*request, "get", record.id]) == 0
    assert json.loads(capsys.readouterr().out)["item"]["status"] == "retracted"
    actions = (["archive", record.id], ["retract", record.id, "--reason", "Review"], ["delete", record.id, "--yes"])
    for action in actions:
        assert main([*request, *action]) == ConflictError.exit_code
        capsys.readouterr()
    output = tmp_path / "restore"
    assert main([*request, "export", "--output", str(output), "--export-format", "markdown-dir"]) == ConflictError.exit_code
    assert not output.exists()
    assert archived.is_file() and record.file_path.read_bytes() == original
