"""Isolated canonical SQLite authority for the Phase 2 comparison.

A SQLite row owns an item's exact UTF-8 Markdown and physical exchange name.
Exports are editable snapshots. Only an explicit import can change SQLite.
The production CLI never selects this experimental authority.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from statelore import SCHEMA_VERSION
from statelore.errors import ConflictError, MalformedRecordError, NotFoundError, SecurityError, StoreError
from statelore.graph import analyze_records
from statelore.model import Confidence, Handoff, HandoffStatus, KnowledgeRecord, RecordStatus
from statelore.paths import validate_safe_slug
from statelore.safe_fs import DEFAULT_MAX_READ_BYTES, atomic_write_text, is_reparse_or_symlink, safe_read_text, store_lock
from statelore.store import MemoryStore, StoreSnapshot

_APPLICATION_ID = 0x53544C43
_DB_VERSION = 1
_MANIFEST = ".statelore-sqlite-export.json"
_DIRS = {("records",), ("handoffs",), ("archive", "records"), ("archive", "handoffs")}
_RETIRED_STATUSES = {RecordStatus.ARCHIVED, RecordStatus.RETRACTED, RecordStatus.SUPERSEDED, HandoffStatus.COMPLETED}
_SELECT = "SELECT id, path, markdown, digest FROM items"
_UPSERT = """
    INSERT INTO items VALUES (?, ?, ?, ?)
    ON CONFLICT(id) DO UPDATE SET path = excluded.path, markdown = excluded.markdown, digest = excluded.digest
"""


class _Row(NamedTuple):
    id: str
    path: str
    markdown: str
    digest: str

    @property
    def archived(self) -> bool:
        return self.path.startswith("archive/")


def sqlite_features() -> dict[str, str | bool]:
    """Probe FTS5 separately. Canonical storage does not require the extension."""
    db = sqlite3.connect(":memory:")
    try:
        try:
            db.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")
        except sqlite3.OperationalError:
            fts5 = False
        else:
            fts5 = True
        return {"sqlite_version": sqlite3.sqlite_version, "fts5": fts5, "journal_mode": "delete"}
    finally:
        db.close()


def _digest(raw: str) -> str:
    data = raw.encode("utf-8")
    if len(data) > DEFAULT_MAX_READ_BYTES:
        raise StoreError("Markdown item exceeds the store file size limit.")
    return hashlib.sha256(data).hexdigest()


def _decode(row: _Row) -> KnowledgeRecord | Handoff:
    if not all(isinstance(value, str) for value in row):
        raise StoreError("Invalid SQLite item column types.")
    path = PurePosixPath(row.path)
    if (
        path.as_posix() != row.path or path.parts[:-1] not in _DIRS or path.suffix.casefold() != ".md"
        or not path.stem.isascii() or path.stem.casefold() != validate_safe_slug(row.id)
    ):
        raise SecurityError("SQLite item has an invalid exchange path.")
    if _digest(row.markdown) != row.digest:
        raise StoreError(f"SQLite Markdown digest mismatch for {row.id!r}.")
    item: KnowledgeRecord | Handoff
    if path.parent.name == "records":
        item = KnowledgeRecord.from_markdown(row.markdown)
        historical = item.status in {RecordStatus.ARCHIVED, RecordStatus.RETRACTED}
    else:
        item = Handoff.from_markdown(row.markdown)
        historical = item.status == HandoffStatus.ARCHIVED
    if item.id != row.id or (row.archived and not historical):
        raise MalformedRecordError(f"SQLite item {row.id!r} disagrees with its identity or archive status.")
    item.file_digest = row.digest
    return item


def _assert_acyclic(records: list[KnowledgeRecord]) -> None:
    if analyze_records(records).cycles:
        raise ConflictError("The Markdown records contain a supersedes cycle. Resolve it before applying this change.")


def _validate_manifest(document: object, project_id: str) -> dict[str, object]:
    if not isinstance(document, dict) or document.get("project_id") != project_id:
        raise ConflictError("The exchange manifest identifies a different project.")
    token = document.get("authority")
    revision = document.get("revision")
    version = document.get("exchange_version")
    if (
        not isinstance(token, str) or len(token) != 32 or any(char not in "0123456789abcdef" for char in token)
        or type(revision) is not int or revision < 0 or type(version) is not int or version != 1
    ):
        raise StoreError("Invalid SQLite exchange manifest identity or revision.")
    return {"exchange_version": version, "project_id": project_id, "authority": token, "revision": revision}


def _snapshot(rows: list[_Row], *, include_archived: bool) -> StoreSnapshot:
    result = StoreSnapshot()
    for row in rows:
        item = _decode(row)
        if row.archived and not include_archived:
            continue
        if isinstance(item, KnowledgeRecord):
            (result.archived_records if row.archived else result.records).append(item)
        else:
            (result.archived_handoffs if row.archived else result.handoffs).append(item)
    return result


def _read_markdown(source: MemoryStore) -> tuple[list[_Row], dict[str, object] | None]:
    """Read one verified Markdown store under its cooperating-writer lock."""
    source._verify_approval()
    if not source.root.exists():
        return [], None
    with store_lock(source.root):
        source._verify_approval()
        if source._journal.has_pending_write():
            raise ConflictError("Finish the pending Markdown transaction before importing a copy.")
        if (source.meta_file.exists() or source.meta_file.is_symlink()) and source.read_existing_project_id() != source.project_id:
            raise ConflictError("The Markdown store metadata is invalid or names a different project.")
        snapshot = source._read_snapshot(include_archived=True)
        if snapshot.errors:
            raise ConflictError(f"The Markdown store has unresolved files. Check {snapshot.errors[0].path!r} before importing.")
        _assert_acyclic([*snapshot.records, *snapshot.archived_records])
        rows = []
        items: list[KnowledgeRecord | Handoff] = [
            *snapshot.records, *snapshot.archived_records, *snapshot.handoffs, *snapshot.archived_handoffs,
        ]
        for item in items:
            if item.file_path is None:
                raise StoreError("The Markdown snapshot did not include a physical path.")
            source._verify_approval()
            markdown = safe_read_text(source.root, item.file_path, canonical_root=True)
            source._verify_approval()
            digest = _digest(markdown)
            if digest != item.file_digest:
                raise ConflictError("Markdown changed during import. Retry from a stable copy.")
            rows.append(_Row(item.id, item.file_path.relative_to(source.root).as_posix(), markdown, digest))
        registry = source._item_registry()
        if {(item_id, path.relative_to(source.root).as_posix()) for item_id, paths in registry.items() for path in paths} != {
            (row.id, row.path) for row in rows
        }:
            raise ConflictError("Markdown identities changed during import. Retry from a stable copy.")
        manifest_path = source.root / _MANIFEST
        if not (manifest_path.exists() or manifest_path.is_symlink()):
            return rows, None
        try:
            manifest = json.loads(safe_read_text(source.root, manifest_path, max_bytes=8192))
        except (ValueError, RecursionError) as exc:
            raise StoreError("Invalid SQLite exchange manifest.") from exc
        return rows, _validate_manifest(manifest, source.project_id)


class SqliteAuthority:
    """Canonical SQLite experiment using one connection and one snapshot/transaction per operation."""

    def __init__(self, root: Path, project_id: str) -> None:
        if is_reparse_or_symlink(root):
            raise SecurityError("The SQLite authority must use a real dedicated directory.")
        self.root = root.resolve()
        self.project_id = validate_safe_slug(project_id, field_name="project_id")
        self.path = self.root / "authority.sqlite3"

    @contextmanager
    def _transaction(self, *, write: bool = False, create: bool = False) -> Iterator[sqlite3.Connection]:
        if is_reparse_or_symlink(self.root) or any(
            is_reparse_or_symlink(self.root / f"{self.path.name}{suffix}") for suffix in ("", "-journal", "-wal", "-shm")
        ):
            raise SecurityError("A SQLite database or journal path is a symlink or reparse point.")
        if any((self.root / name).exists() for name in ("store.toml", "records", "handoffs", "archive")):
            raise ConflictError("The SQLite authority must use a directory separate from Markdown stores.")
        if any((self.root / f"{self.path.name}{suffix}").exists() for suffix in ("-wal", "-shm")):
            raise StoreError("The experimental SQLite authority requires a rollback journal.")
        if create:
            self.root.mkdir(parents=True, exist_ok=True)
        db: sqlite3.Connection | None = None
        try:
            mode = "rwc" if create else "rw"
            db = sqlite3.connect(f"{self.path.as_uri()}?mode={mode}", uri=True, timeout=5, isolation_level=None)
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2 * DEFAULT_MAX_READ_BYTES)
            db.execute("PRAGMA trusted_schema = OFF")
            if db.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
                raise StoreError("The experimental SQLite authority requires journal_mode=delete.")
            if write:
                db.execute("PRAGMA synchronous = FULL")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            application = db.execute("PRAGMA application_id").fetchone()[0]
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if create and application == version == 0 and not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                db.execute("CREATE TABLE authority (project_id TEXT NOT NULL, token TEXT NOT NULL, revision INTEGER NOT NULL)")
                db.execute("CREATE TABLE items (id TEXT PRIMARY KEY NOT NULL, path TEXT UNIQUE NOT NULL, markdown TEXT NOT NULL, digest TEXT NOT NULL)")
                db.execute("INSERT INTO authority VALUES (?, ?, 0)", (self.project_id, uuid.uuid4().hex))
                db.execute(f"PRAGMA application_id = {_APPLICATION_ID}")
                db.execute(f"PRAGMA user_version = {_DB_VERSION}")
            elif application != _APPLICATION_ID or version != _DB_VERSION:
                raise StoreError("Invalid SQLite authority application ID or schema version.")
            identities = db.execute("SELECT project_id FROM authority LIMIT 2").fetchall()
            if identities != [(self.project_id,)]:
                raise ConflictError("The SQLite authority names a different or ambiguous project.")
            yield db
            db.commit()
        except sqlite3.IntegrityError as exc:
            raise ConflictError("SQLite item IDs or paths conflict.") from exc
        except sqlite3.DatabaseError as exc:
            raise StoreError(f"SQLite authority unavailable: {exc}") from exc
        finally:
            if db is not None:
                db.close()

    def _manifest(self, db: sqlite3.Connection) -> dict[str, object]:
        token, revision = db.execute("SELECT token, revision FROM authority").fetchone()
        return _validate_manifest(
            {"exchange_version": 1, "project_id": self.project_id, "authority": token, "revision": revision}, self.project_id,
        )

    def import_from(self, source: MemoryStore) -> None:
        """Adopt a clean copy, or explicitly import edits based on the latest export."""
        if source.project_id != self.project_id:
            raise ConflictError("The Markdown source names a different project.")
        if source.root.is_relative_to(self.root) or self.root.is_relative_to(source.root):
            raise ConflictError("Use separate directories for the Markdown copy and SQLite authority.")
        incoming, manifest = _read_markdown(source)
        for row in incoming:
            _decode(row)
        with self._transaction(write=True, create=True) as db:
            current = {row[0]: _Row(*row) for row in db.execute(_SELECT)}
            update = {row.id: row for row in incoming}
            if current == update:
                return
            identity = self._manifest(db)
            if identity["revision"] != 0:
                if manifest != identity:
                    raise ConflictError("Markdown is not based on the current export. Export again and reapply the edits.")
                if current.keys() - update.keys():
                    raise ConflictError("Import would omit existing IDs. Preserve the files or archive them explicitly first.")
                for item_id in current.keys() & update.keys():
                    self._validate_transition(current[item_id], update[item_id])
            db.executemany(_UPSERT, (row for row in incoming if current.get(row.id) != row))
            db.execute("UPDATE authority SET revision = revision + 1")

    def load_snapshot(self, *, include_archived: bool = False) -> StoreSnapshot:
        with self._transaction() as db:
            rows = [_Row(*row) for row in db.execute(f"{_SELECT} ORDER BY id")]
        return _snapshot(rows, include_archived=include_archived)

    @staticmethod
    def _find(db: sqlite3.Connection, item_id: str) -> _Row | None:
        row = db.execute(f"{_SELECT} WHERE id = ?", (item_id,)).fetchone()
        return None if row is None else _Row(*row)

    def get_item(self, item_id: str) -> KnowledgeRecord | Handoff:
        item_id = validate_safe_slug(item_id, field_name="id")
        with self._transaction() as db:
            row = self._find(db, item_id)
        if row is None:
            raise NotFoundError(f"Item not found: {item_id!r}")
        return _decode(row)

    @staticmethod
    def _validate_transition(old: _Row, new: _Row) -> None:
        prior, incoming = _decode(old), _decode(new)
        if type(prior) is not type(incoming) or prior.created_at != incoming.created_at:
            raise ConflictError(f"Item {new.id!r} changed stable identity fields.")
        if (old.archived and not new.archived) or (prior.status in _RETIRED_STATUSES and MemoryStore._live(incoming)):
            raise ConflictError(f"Item {new.id!r} cannot be restored by reusing its retired identity.")

    def put(self, item: KnowledgeRecord | Handoff, *, archive: bool = False) -> None:
        """Persist a prevalidated model and its predecessor transitions in one transaction."""
        item_id = validate_safe_slug(item.id, field_name="id")
        if item_id != item.id:
            raise MalformedRecordError("Model ID must be canonical before saving.")
        if archive:
            if isinstance(item, KnowledgeRecord):
                if item.status != RecordStatus.RETRACTED:
                    item = replace(item, status=RecordStatus.ARCHIVED)
            else:
                item = replace(item, status=HandoffStatus.ARCHIVED)
        folder = "records" if isinstance(item, KnowledgeRecord) else "handoffs"
        if archive:
            folder = f"archive/{folder}"
        with self._transaction(write=True, create=True) as db:
            current = self._find(db, item_id)
            if current is not None and current.digest != item.file_digest:
                raise ConflictError(f"Item {item_id!r} changed or already exists. Read the current item before updating it.")
            name = PurePosixPath(current.path).name if current is not None else f"{item_id}.md"
            path = f"{folder}/{name}"
            if isinstance(item, Handoff) and item.status in {HandoffStatus.OPEN, HandoffStatus.BLOCKED, HandoffStatus.COMPLETED}:
                priors = self._handoff_predecessors(db, item)
                item = replace(item, supersedes=list(dict.fromkeys([*item.supersedes, *(prior.id for _, prior in priors)])))
            elif isinstance(item, KnowledgeRecord) and item.supersedes and not archive:
                priors = self._record_predecessors(db, item)
            elif archive and item.supersedes:
                priors = self._archive_predecessors(db, item)
            else:
                priors = []
            markdown = item.to_markdown()
            row = _Row(item_id, path, markdown, _digest(markdown))
            _decode(row)
            if current is not None:
                self._validate_transition(current, row)
            if row == current and not priors:
                return
            db.execute(_UPSERT, row)
            for old, prior in priors:
                updated: KnowledgeRecord | Handoff
                if isinstance(prior, KnowledgeRecord):
                    updated = replace(prior, status=RecordStatus.SUPERSEDED, updated_at=item.updated_at)
                else:
                    updated = replace(prior, status=HandoffStatus.SUPERSEDED, updated_at=item.updated_at)
                payload = updated.to_markdown()
                db.execute(_UPSERT, _Row(old.id, old.path, payload, _digest(payload)))
            db.execute("UPDATE authority SET revision = revision + 1")

    @staticmethod
    def _handoff_predecessors(db: sqlite3.Connection, item: Handoff) -> list[tuple[_Row, KnowledgeRecord | Handoff]]:
        result: list[tuple[_Row, KnowledgeRecord | Handoff]] = []
        for values in db.execute(f"{_SELECT} WHERE path LIKE 'handoffs/%' AND id != ?", (item.id,)):
            row = _Row(*values)
            prior = _decode(row)
            if MemoryStore._compatible_lineage(item, prior) and MemoryStore._live(prior):
                result.append((row, prior))
        return result

    def _record_predecessors(self, db: sqlite3.Connection, item: KnowledgeRecord) -> list[tuple[_Row, KnowledgeRecord | Handoff]]:
        records = []
        result: list[tuple[_Row, KnowledgeRecord | Handoff]] = []
        found = set()
        for values in db.execute(f"{_SELECT} WHERE id != ? AND (path LIKE 'records/%' OR path LIKE 'archive/records/%')", (item.id,)):
            row = _Row(*values)
            prior = _decode(row)
            if not isinstance(prior, KnowledgeRecord):
                raise StoreError("Expected a knowledge record in the SQLite record set.")
            records.append(prior)
            if row.id in item.supersedes:
                found.add(row.id)
                if prior.confidence == Confidence.VERIFIED and item.confidence != Confidence.VERIFIED:
                    raise ConflictError(f"Cannot supersede verified record {row.id!r} at lower confidence.")
                if not row.archived and prior.status == RecordStatus.ACTIVE:
                    result.append((row, prior))
        _assert_acyclic([*records, item])
        if set(item.supersedes) - found:
            raise NotFoundError("One or more superseded records are missing.")
        return result

    def _archive_predecessors(
        self, db: sqlite3.Connection, item: KnowledgeRecord | Handoff,
    ) -> list[tuple[_Row, KnowledgeRecord | Handoff]]:
        rows: dict[str, _Row] = {}

        def lookup(item_id: str) -> KnowledgeRecord | Handoff | None:
            row = self._find(db, item_id)
            if row is None:
                return None
            rows[item_id] = row
            return _decode(row)

        # Reuse the canonical lineage policy without reading a second store.
        policy = MemoryStore(self.root, self.project_id)
        return [
            (rows[prior.id], prior) for _, prior in policy._lineage([item], lookup)
            if not rows[prior.id].archived and policy._live(prior)
        ]

    def export_markdown(self, destination: Path) -> Path:
        """Publish a complete byte-preserving Markdown snapshot at a new destination."""
        if is_reparse_or_symlink(destination):
            raise SecurityError("Refusing a linked Markdown export destination.")
        destination = destination.resolve()
        if destination.exists() or destination.is_relative_to(self.root):
            raise ConflictError("Use a new export directory outside the SQLite authority.")
        with self._transaction() as db:
            rows = [_Row(*row) for row in db.execute(f"{_SELECT} ORDER BY id")]
            manifest = self._manifest(db)
        for row in rows:
            _decode(row)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="statelore-export-", dir=destination.parent) as temp:
            staging = Path(temp) / "snapshot"
            staging.mkdir()
            for row in rows:
                atomic_write_text(staging, staging / row.path, row.markdown)
            atomic_write_text(staging, staging / _MANIFEST, json.dumps(manifest, indent=2) + "\n")
            if destination.exists() or is_reparse_or_symlink(destination):
                raise ConflictError("Export destination appeared while preparing the snapshot.")
            os.rename(staging, destination)
        return destination

    def export_json(self, destination: Path) -> Path:
        """Export the schema-v1 semantic view. Markdown carries the byte-exact rollback copy."""
        if is_reparse_or_symlink(destination):
            raise SecurityError("Refusing a linked JSON export destination.")
        destination = destination.resolve()
        if destination.is_relative_to(self.root):
            raise ConflictError("Use a JSON export destination outside the SQLite authority.")
        with self._transaction() as db:
            rows = [_Row(*row) for row in db.execute(f"{_SELECT} ORDER BY id")]
            manifest = self._manifest(db)
        snapshot = _snapshot(rows, include_archived=True)
        result: dict[str, object] = {"schema_version": SCHEMA_VERSION, "exchange": manifest}
        for key in ("records", "archived_records", "handoffs", "archived_handoffs"):
            result[key] = [item.to_dict() for item in getattr(snapshot, key)]
        destination.parent.mkdir(parents=True, exist_ok=True)
        return atomic_write_text(destination.parent, destination, json.dumps(result, indent=2, ensure_ascii=False) + "\n")
