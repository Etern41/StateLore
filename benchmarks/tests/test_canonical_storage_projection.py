from __future__ import annotations

import os
from pathlib import Path

from benchmarks.canonical_storage import FIXTURE_HEAD, PROJECT, StrictProjection, assert_resume_scope, resume, snapshot_key
from benchmarks.rc_performance import write_fixture

from statelore.model import RecordKind, RecordStatus
from statelore.store import MemoryStore


def _store(tmp_path: Path) -> StrictProjection:
    store = StrictProjection(tmp_path / "store", PROJECT)
    store.add_record(kind=RecordKind.FACT, title="Metadata reconciliation", tags=["fixture"], record_id="rec-fixture")
    return store


def test_snapshot_reconciles_exact_bytes_when_size_and_mtime_match(tmp_path: Path) -> None:
    store = _store(tmp_path)
    first = store.load_snapshot().records[0]
    path = store.records_dir / "rec-fixture.md"
    previous = path.stat()
    path.write_bytes(path.read_bytes().replace(b"Metadata reconciliation", b"External reconciliation"))
    os.utime(path, ns=(previous.st_atime_ns, previous.st_mtime_ns))
    current = path.stat()
    assert (current.st_size, current.st_mtime_ns) == (previous.st_size, previous.st_mtime_ns)

    snapshot = store.load_snapshot()
    assert snapshot.records[0].title == "External reconciliation"
    assert snapshot.records[0].file_digest != first.file_digest
    assert snapshot_key(snapshot) == snapshot_key(MemoryStore(store.root, PROJECT).load_snapshot())
    path.unlink()
    assert store.load_snapshot().records == []
    assert path not in store.parsed


def test_projection_cache_isolated_from_mutable_snapshot_elements(tmp_path: Path) -> None:
    store = _store(tmp_path)
    first = store.load_snapshot().records[0]
    first.tags.append("caller-only")
    first.status = RecordStatus.RETRACTED
    second = store.load_snapshot().records[0]
    assert second.tags == ["fixture"]
    assert second.status == RecordStatus.ACTIVE
    assert store.hits >= 1


def test_malformed_archive_still_hides_cached_live_twin(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assert store.load_snapshot().records
    archive = store.archive_records_dir / "REC-FIXTURE.MD"
    archive.write_bytes(b"invalid UTF-8 \xff")
    snapshot = store.load_snapshot(include_archived=True)
    reference = MemoryStore(store.root, PROJECT).load_snapshot(include_archived=True)
    assert not snapshot.records and not snapshot.archived_records
    assert snapshot.errors
    assert snapshot_key(snapshot) == snapshot_key(reference)


def test_recovery_workload_matches_handoff_and_serializes_its_related_records(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = StrictProjection(tmp_path / "store", PROJECT)
    store.init()
    write_fixture(store.root, workspace, 3, FIXTURE_HEAD, False)
    assert_resume_scope(resume(store, workspace), 3)
