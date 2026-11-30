"""Restart and freshness behavior of the canonical Markdown store."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from statelore.errors import ConflictError, StoreError
from statelore.model import HandoffStatus, RecordKind, RecordStatus
from statelore.store import MemoryStore


@pytest.mark.parametrize("kind", ["record", "handoff"])
def test_restart_finishes_retiring_predecessor_before_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    store = MemoryStore(tmp_path / "store", "demo-project")
    if kind == "record":
        prior = store.add_record(kind=RecordKind.DECISION, title="Previous format", record_id="rec-previous")
    else:
        prior = store.add_handoff(task="format", summary="Previous format", next_step="Verify", handoff_id="ho-previous")
    assert prior.file_path is not None
    original = os.replace

    def fail_predecessor(source: str, target: str) -> None:
        if Path(target) == prior.file_path:
            raise OSError("simulated failure during predecessor retirement")
        original(source, target)

    with monkeypatch.context() as fault:
        fault.setattr(os, "replace", fail_predecessor)
        with pytest.raises(StoreError, match="simulated failure"):
            if kind == "record":
                store.add_record(kind=RecordKind.DECISION, title="New format", supersedes=[prior.id], record_id="rec-new")
            else:
                store.add_handoff(task="format", summary="New format", next_step="Verify", handoff_id="ho-new")

    restarted = MemoryStore(store.root, store.project_id)
    restarted.archive_item("rec-new" if kind == "record" else "ho-new")
    status = restarted.get_item(prior.id).status
    assert status == (RecordStatus.SUPERSEDED if kind == "record" else HandoffStatus.SUPERSEDED)


def test_restart_finishes_retraction_before_next_lookup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = MemoryStore(tmp_path / "store", "demo-project")
    item = store.add_record(kind=RecordKind.FACT, title="Retract this")
    original = Path.unlink

    def fail_source(path: Path, *args: object, **kwargs: object) -> None:
        if path == item.file_path:
            raise PermissionError("simulated failure before source removal")
        original(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", fail_source)
        with pytest.raises((StoreError, PermissionError), match="simulated failure"):
            store.archive_item(item.id, retract=True)

    restarted = MemoryStore(store.root, store.project_id)
    assert not restarted.search_records(query="Retract this")
    assert restarted.get_item(item.id).status == RecordStatus.RETRACTED


def test_archived_handoff_id_cannot_be_reused(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo-project")
    item = store.add_handoff(task="a", summary="Archived", next_step="Review", handoff_id="ho-history")
    store.archive_item(item.id)
    with pytest.raises(ConflictError):
        store.add_handoff(task="b", summary="Another task", next_step="Review", handoff_id=item.id)


def test_same_size_restored_mtime_edit_is_visible(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo-project")
    item = store.add_record(kind=RecordKind.FACT, title="oldgrain")
    assert item.file_path is not None
    before = item.file_path.stat()
    item.file_path.write_bytes(item.file_path.read_bytes().replace(b"oldgrain", b"newgrain"))
    os.utime(item.file_path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert [record.id for record, _ in store.search_records(query="newgrain")] == [item.id]
    assert not store.search_records(query="oldgrain")


def test_legacy_transitive_predecessor_stays_retired_after_archive(tmp_path: Path) -> None:
    store = MemoryStore(tmp_path / "store", "demo")
    old = store.add_record(kind=RecordKind.DECISION, title="Original layout")
    assert old.file_path is not None
    original = old.file_path.read_bytes()
    middle = store.add_record(kind=RecordKind.DECISION, title="Intermediate layout", supersedes=[old.id])
    old.file_path.write_bytes(original)  # Simulate the unfinished predecessor update from v0.2.
    latest = store.add_record(kind=RecordKind.DECISION, title="Latest layout", supersedes=[middle.id])
    assert not store.search_records(query="Original layout")
    store.archive_item(latest.id)
    assert not store.search_records(query="Original layout")
    assert store.get_item(old.id).status == RecordStatus.SUPERSEDED
