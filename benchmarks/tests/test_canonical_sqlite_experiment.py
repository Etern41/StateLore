"""Synthetic qualification for the isolated Phase 2 authority."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from typing import cast

import pytest
from benchmarks.canonical_sqlite import SqliteAuthority, sqlite_features

from statelore.brief import build_brief
from statelore.errors import ConflictError, NotFoundError, StoreError
from statelore.model import Confidence, Handoff, HandoffStatus, KnowledgeRecord, RecordKind, RecordStatus, utc_now_iso
from statelore.paths import compute_checkout_id
from statelore.store import MemoryStore


def _record(item_id: str, **fields: str) -> KnowledgeRecord:
    now = utc_now_iso()
    return KnowledgeRecord(
        id=item_id, kind=RecordKind.FACT, status=RecordStatus.ACTIVE, confidence=Confidence.OBSERVED,
        title=fields.get("title", item_id), body=fields.get("body", ""), created_at=now, updated_at=now,
    )


def _handoff(item_id: str, *, status: HandoffStatus = HandoffStatus.OPEN) -> Handoff:
    now = utc_now_iso()
    return Handoff(
        id=item_id, task="demo", status=status, summary=item_id, next_step="Recheck evidence",
        created_at=now, updated_at=now, checkout_id="checkout", branch="main",
    )


def test_import_export_rollback_preserves_fields_bytes_and_retrieval(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    source = MemoryStore(tmp_path / "source", "demo")
    record = source.add_record(
        kind=RecordKind.DECISION, title="Use portable evidence", confidence=Confidence.VERIFIED,
        body="Причина и проверка", topic="evidence", scope="project", source="review", agent="tester",
        git_sha="a" * 40, branch="main", tags=["migration"], paths=["README.md"], evidence=["evidence detail"],
    )
    assert record.file_path is not None
    record.file_path.write_bytes(record.file_path.read_bytes().replace(b"\n", b"\r\n"))
    old = source.add_record(kind=RecordKind.NEGATIVE_RESULT, title="Rejected estimate")
    archived = source.archive_item(old.id, retract=True, reason="Replaced with observed experiment")
    archived.rename(archived.with_suffix(".tmp")).rename(archived.with_suffix(".MD"))
    handoff = source.add_handoff(
        task="demo", summary="Resume migration check", next_step="Verify portable evidence",
        checkout_id=compute_checkout_id(project), related_records=[record.id], achieved=["retained example"],
        evidence=["evidence detail"], open_work=["open task"], risks=["check uncertainty"],
    )
    store = SqliteAuthority(tmp_path / "db", "demo")
    source_bytes = {path.relative_to(source.root): path.read_bytes() for path in source.root.rglob("*") if path.suffix.casefold() == ".md"}
    store.import_from(source)

    assert sqlite_features()["journal_mode"] == "delete"
    for item in (record, old, handoff):
        expected = source.get_item(item.id)
        actual = store.get_item(item.id)
        assert actual.to_dict() == expected.to_dict()
        assert actual.file_digest == expected.file_digest
    md_brief = build_brief(source, project)
    sql_brief = build_brief(cast(MemoryStore, store), project)
    assert sql_brief.matched_handoff is not None and md_brief.matched_handoff is not None
    assert sql_brief.matched_handoff.to_dict() == md_brief.matched_handoff.to_dict()
    def search(authority: MemoryStore) -> list[tuple[str, str]]:
        return [(item.id, status) for item, status in MemoryStore.search_records(authority, query="portable evidence")]
    assert search(cast(MemoryStore, store)) == search(source) == [(record.id, "active")]

    exported = store.export_markdown(tmp_path / "rollback")
    output = MemoryStore(exported, "demo")
    restored = SqliteAuthority(tmp_path / "import-again", "demo")
    restored.import_from(output)
    assert {path.relative_to(exported): path.read_bytes() for path in exported.rglob("*") if path.suffix.casefold() == ".md"} == source_bytes
    assert {path: (source.root / path).read_bytes() for path in source_bytes} == source_bytes
    assert restored.get_item(old.id).to_dict() == source.get_item(old.id).to_dict()
    json_payload = json.loads(store.export_json(tmp_path / "semantic.json").read_text(encoding="utf-8"))
    assert json_payload["records"][0]["id"] == record.id
    assert json_payload["archived_records"][0]["retraction_reason"] == "Replaced with observed experiment"
    assert not list(store.root.rglob("*.md"))


def test_edits_require_explicit_reimport_and_current_revision(tmp_path: Path) -> None:
    store = SqliteAuthority(tmp_path / "db", "demo")
    record = _record("rec-known", title="Original text")
    store.put(record)
    old = store.export_markdown(tmp_path / "old-export")
    copy = store.export_markdown(tmp_path / "current-export")
    path = copy / "records" / f"{record.id}.md"
    path.write_bytes(path.read_bytes().replace(b"Original text", b"Manual edit"))
    assert store.get_item(record.id).to_dict()["title"] == "Original text"

    store.import_from(MemoryStore(copy, "demo"))
    assert store.get_item(record.id).to_dict()["title"] == "Manual edit"
    stale = old / "records" / f"{record.id}.md"
    stale.write_bytes(stale.read_bytes().replace(b"Original text", b"Stale edit"))
    with pytest.raises(ConflictError, match="current export"):
        store.import_from(MemoryStore(old, "demo"))
    assert store.get_item(record.id).to_dict()["title"] == "Manual edit"
    assert b"Stale edit" in stale.read_bytes()

    missing = store.export_markdown(tmp_path / "missing")
    (missing / "records" / f"{record.id}.md").unlink()
    with pytest.raises(ConflictError, match="omit existing IDs"):
        store.import_from(MemoryStore(missing, "demo"))
    assert store.get_item(record.id).to_dict()["title"] == "Manual edit"


@pytest.mark.parametrize("damage", ["malformed", "archive", "duplicate", "cycle", "metadata"])
def test_invalid_markdown_import_preserves_source_and_does_not_create_authority(tmp_path: Path, damage: str) -> None:
    source = MemoryStore(tmp_path / "source", "demo")
    item = source.add_record(kind=RecordKind.FACT, title="Source item")
    assert item.file_path is not None
    if damage == "malformed":
        item.file_path.write_bytes(b"not a record")
    elif damage == "archive":
        source.archive_item(item.id, retract=True).write_bytes(b"not a valid archived record")
    elif damage == "duplicate":
        original = item.file_path.read_bytes()
        source.archive_item(item.id)
        item.file_path.write_bytes(original)
    elif damage == "metadata":
        source.meta_file.write_bytes(b"not a StateLore store declaration")
    else:
        item.file_path.write_text(replace(item, supersedes=[item.id]).to_markdown(), encoding="utf-8")
    before = {path: path.read_bytes() for path in source.root.rglob("*.md")}
    store = SqliteAuthority(tmp_path / "db", "demo")

    with pytest.raises(ConflictError):
        store.import_from(source)

    assert not store.path.exists()
    assert {path: path.read_bytes() for path in before} == before


def test_invalid_exchange_manifest_is_not_adopted(tmp_path: Path) -> None:
    store = SqliteAuthority(tmp_path / "db", "demo")
    store.put(_record("rec-known"))
    exported = store.export_markdown(tmp_path / "out")
    manifest_path = exported / ".statelore-sqlite-export.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["revision"] = True
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    reimport = SqliteAuthority(tmp_path / "reimport", "demo")
    with pytest.raises(StoreError, match="manifest identity or revision"):
        reimport.import_from(MemoryStore(exported, "demo"))
    assert not reimport.path.exists()


def test_corrupt_rows_are_not_returned_or_exported(tmp_path: Path) -> None:
    store = SqliteAuthority(tmp_path / "db", "demo")
    item = _record("rec-good")
    store.put(item)
    with closing(sqlite3.connect(store.path)) as db, db:
        db.execute("UPDATE items SET markdown = ? WHERE id = ?", ("damaged fixture", item.id))
    destination = tmp_path / "export"
    with pytest.raises(StoreError, match="digest mismatch"):
        store.get_item(item.id)
    with pytest.raises(StoreError, match="digest mismatch"):
        store.load_snapshot()
    with pytest.raises(StoreError, match="digest mismatch"):
        store.export_markdown(destination)
    assert not destination.exists()


def test_corrupt_database_is_not_recreated_by_put(tmp_path: Path) -> None:
    store = SqliteAuthority(tmp_path / "db", "demo")
    item = _record("rec-known")
    store.put(item)
    broken = b"not an SQLite database in this fixture"
    store.path.write_bytes(broken)
    with pytest.raises(StoreError, match="authority unavailable"):
        store.put(_record("rec-new"))
    assert store.path.read_bytes() == broken


def test_put_retires_predecessors_and_prevents_reuse_or_resume(tmp_path: Path) -> None:
    store = SqliteAuthority(tmp_path / "db", "demo")
    prior = replace(_record("rec-prior"), confidence=Confidence.VERIFIED)
    store.put(prior)
    next_item = replace(_record("rec-next"), supersedes=[prior.id])
    with pytest.raises(ConflictError, match="lower confidence"):
        store.put(next_item)
    store.put(replace(next_item, confidence=Confidence.VERIFIED))
    assert store.get_item(prior.id).status == RecordStatus.SUPERSEDED
    stale = store.get_item(prior.id)
    assert isinstance(stale, KnowledgeRecord)
    with pytest.raises(ConflictError, match="cannot be restored"):
        store.put(replace(stale, status=RecordStatus.ACTIVE))
    committed = store.get_item(next_item.id)
    assert isinstance(committed, KnowledgeRecord)
    store.put(replace(committed, status=RecordStatus.RETRACTED, retraction_reason="Corrected"), archive=True)
    assert store.get_item(next_item.id).status == RecordStatus.RETRACTED
    with pytest.raises(ConflictError, match="cannot be restored"):
        store.put(store.get_item(next_item.id))
    assert store.get_item(prior.id).status == RecordStatus.SUPERSEDED

    older = _handoff("ho-older")
    complete = _handoff("ho-complete", status=HandoffStatus.COMPLETED)
    store.put(older)
    store.put(complete)
    assert store.get_item(older.id).status == HandoffStatus.SUPERSEDED
    assert store.get_item(complete.id).supersedes == [older.id]
    store.put(store.get_item(complete.id), archive=True)
    assert store.get_item(complete.id).status == HandoffStatus.ARCHIVED
    assert store.get_item(older.id).status == HandoffStatus.SUPERSEDED


@pytest.mark.parametrize("kind", ["record", "handoff"])
def test_process_exit_rolls_back_both_rows_in_supersession(tmp_path: Path, kind: str) -> None:
    store = SqliteAuthority(tmp_path / "db", "demo")
    older: KnowledgeRecord | Handoff = _record("rec-older") if kind == "record" else _handoff("ho-older")
    store.put(older)
    command = """
from contextlib import contextmanager
from dataclasses import replace
import os
from pathlib import Path
import sys
from benchmarks.canonical_sqlite import SqliteAuthority
from statelore.model import HandoffStatus, KnowledgeRecord

authority = SqliteAuthority(Path(sys.argv[1]), 'demo')
original = authority._transaction

@contextmanager
def interrupt(**options):
    with original(**options) as db:
        db.execute('PRAGMA cache_size = 5')
        yield db
        os._exit(73)

previous = authority.get_item(sys.argv[2])
authority._transaction = interrupt
if isinstance(previous, KnowledgeRecord):
    successor = replace(previous, id='rec-during', file_digest=None, supersedes=[previous.id], body='q' * 200_000)
else:
    successor = replace(previous, id='ho-during', file_digest=None, status=HandoffStatus.COMPLETED, body='q' * 200_000)
authority.put(successor)
"""
    source = Path(__file__).resolve().parents[2]
    run = subprocess.run(
        [sys.executable, "-B", "-c", command, str(store.root), older.id],
        cwd=source, env={**os.environ, "PYTHONPATH": str(source / "src")}, check=False, capture_output=True, timeout=30,
    )
    assert run.returncode == 73, run.stderr.decode(errors="replace")
    assert store.path.with_name(f"{store.path.name}-journal").stat().st_size > 512

    restarted = SqliteAuthority(store.root, "demo")
    assert restarted.get_item(older.id).status == older.status
    snapshot = restarted.load_snapshot()
    assert [row.id for row in [*snapshot.records, *snapshot.handoffs]] == [older.id]
    successor_id = "rec-during" if kind == "record" else "ho-during"
    with pytest.raises(NotFoundError):
        restarted.get_item(successor_id)
    if kind == "record":
        restarted.put(replace(_record("rec-after"), supersedes=[older.id]))
    else:
        restarted.put(_handoff("ho-after", status=HandoffStatus.COMPLETED))
    assert restarted.get_item(older.id).status == RecordStatus.SUPERSEDED


def test_concurrent_writers_serialize_and_cas_rejects_stale_update(tmp_path: Path) -> None:
    store = SqliteAuthority(tmp_path / "db", "demo")
    store.import_from(MemoryStore(tmp_path / "empty", "demo"))

    def add(number: int) -> None:
        store.put(_record(f"rec-{number}"))

    with ThreadPoolExecutor(max_workers=4) as threads:
        list(threads.map(add, range(16)))
    assert len(store.load_snapshot().records) == 16
    barrier = Barrier(2, timeout=10)

    def update(title: str) -> bool:
        copy = store.get_item("rec-0")
        assert isinstance(copy, KnowledgeRecord)
        barrier.wait()
        try:
            store.put(replace(copy, title=title))
        except ConflictError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as threads:
        results = list(threads.map(update, ["first writer", "second writer"]))
    assert results.count(True) == results.count(False) == 1
    assert store.get_item("rec-0").to_dict()["title"] in {"first writer", "second writer"}

    with closing(sqlite3.connect(store.path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
