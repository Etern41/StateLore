"""Source-of-truth local Markdown store with rebuildable derived index.

Directory layout inside a project store:
  store.toml            # Store metadata (schema version, project id, created_at)
  records/<id>.md       # Active/superseded/disputed knowledge records
  handoffs/<id>.md      # Open/blocked/completed/superseded work handoffs
  archive/              # Archived/retracted records and handoffs (preserved, out of active brief)
    records/<id>.md
    handoffs/<id>.md
  cache/                # Strictly derived, rebuildable index & logs (safe to delete anytime)
    index.json
"""

from __future__ import annotations

import hashlib
import json
import os
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from statelore import SCHEMA_VERSION, __version__
from statelore.errors import ConflictError, MalformedRecordError, NotFoundError, SecurityError, StoreError
from statelore.git_info import validate_git_sha
from statelore.graph import analyze_records, records_for_branch
from statelore.model import (
    CONFIDENCE_RANK,
    Confidence,
    Handoff,
    HandoffStatus,
    KnowledgeRecord,
    RecordKind,
    RecordStatus,
    chronological_rank,
    generate_id,
    rendered_handoff_body,
    utc_now_iso,
)
from statelore.paths import validate_safe_slug
from statelore.retrieval import lexical_score, normalized, query_terms
from statelore.safe_fs import (
    atomic_write_text,
    ensure_within_root,
    safe_mkdir,
    safe_read_text,
    store_lock,
)
from statelore.security import scan_for_secrets
from statelore.transactions import MarkdownChange, StoreJournal
from statelore.trust import store_identity


@dataclass(frozen=True)
class LoadError:
    """A malformed or unreadable file encountered during store scanning."""

    path: str
    error: str
    kind: str  # record | handoff | security


@dataclass
class StoreSnapshot:
    """Complete read snapshot of a project store without crashing on corrupt files."""

    records: list[KnowledgeRecord] = field(default_factory=list)
    archived_records: list[KnowledgeRecord] = field(default_factory=list)
    handoffs: list[Handoff] = field(default_factory=list)
    archived_handoffs: list[Handoff] = field(default_factory=list)
    errors: list[LoadError] = field(default_factory=list)


class MemoryStore:
    """Local-first Markdown store rooted at ``store_dir``."""

    def __init__(
        self, store_dir: Path, project_id: str, *, journal_dir: Path | None = None, approved_identity: tuple[str, int, int] | None = None
    ) -> None:
        self.root = store_dir.resolve()
        self.project_id = validate_safe_slug(project_id, field_name="project_id")
        self.records_dir = self.root / "records"
        self.handoffs_dir = self.root / "handoffs"
        self.archive_records_dir = self.root / "archive" / "records"
        self.archive_handoffs_dir = self.root / "archive" / "handoffs"
        self._archive_dirs = (self.archive_records_dir, self.archive_handoffs_dir)
        self._item_dirs = (*self._archive_dirs, self.records_dir, self.handoffs_dir)
        self.cache_dir = self.root / "cache"
        self.meta_file = self.root / "store.toml"
        self._approval_path = store_dir
        self._approved_identity = approved_identity
        self._journal = StoreJournal(self.root, journal_dir, self._verify_approval)

    def _verify_approval(self) -> None:
        if self._approved_identity is not None and store_identity(self._approval_path) != self._approved_identity:
            raise SecurityError("The approved directory changed. Confirm it again before using it.")

    def exists(self) -> bool:
        """Return True if the store directory has been initialized."""
        return self.meta_file.is_file() or self.records_dir.is_dir() or self.handoffs_dir.is_dir()

    def read_existing_project_id(self) -> str | None:
        """Return the project id already written in this store, if it has one."""
        if not self.meta_file.is_file() or self.meta_file.is_symlink():
            return None
        raw = safe_read_text(self.root, self.meta_file, max_bytes=8192)
        for line in raw.splitlines():
            if line.startswith("project_id = "):
                try:
                    value = json.loads(line.split("=", 1)[1].strip())
                except json.JSONDecodeError:
                    return None
                if isinstance(value, str):
                    return validate_safe_slug(value, field_name="project_id")
        return None

    def init(self) -> Path:
        """Idempotently initialize the store directory structure."""
        self._verify_approval()
        self.root.mkdir(parents=True, exist_ok=True)
        with store_lock(self.root):
            self._verify_approval()
            safe_mkdir(self.root, self.records_dir)
            safe_mkdir(self.root, self.handoffs_dir)
            safe_mkdir(self.root, self.archive_records_dir)
            safe_mkdir(self.root, self.archive_handoffs_dir)
            safe_mkdir(self.root, self.cache_dir)
            if not self.meta_file.exists():
                now = utc_now_iso()
                toml_text = (
                    f'schema_version = {SCHEMA_VERSION}\n'
                    f'created_by = "statelore {__version__}"\n'
                    f'project_id = {json.dumps(self.project_id)}\n'
                    f'created_at = {json.dumps(now)}\n'
                )
                atomic_write_text(self.root, self.meta_file, toml_text)
        return self.root

    def _item_paths(self, directory: Path, item_id: str | None = None) -> list[Path]:
        verified = ensure_within_root(self.root, directory, canonical_root=True)
        try:
            with os.scandir(verified) as entries:
                if item_id is None:
                    names = sorted(entry.name for entry in entries if entry.name.casefold().endswith(".md"))
                else:
                    filename = f"{item_id}.md"
                    names = sorted(entry.name for entry in entries if entry.name.casefold() == filename)
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise StoreError(f"Cannot enumerate memory directory {directory.relative_to(self.root)}: {exc}") from exc
        return [directory / name for name in names]

    def _item_registry(
        self, item_id: str | None = None, *, directories: tuple[Path, ...] | None = None,
    ) -> dict[str, list[Path]]:
        # An unreadable archive still reserves its ID and can suppress a live twin.
        slots: dict[str, list[Path]] = {}
        for directory in self._item_dirs if directories is None else directories:
            for path in self._item_paths(directory, item_id):
                slots.setdefault(path.stem.casefold(), []).append(path)
        return slots

    def _preferred_path(self, item_id: str, paths: list[Path], *, for_write: bool = False) -> Path:
        if not paths:
            raise NotFoundError(f"Item not found: {item_id!r}")
        if len(paths) == 1:
            return paths[0]
        archived = [path for path in paths if path.parent in self._archive_dirs]
        if for_write or len(archived) != 1 or len({path.parent.name.casefold() for path in paths}) != 1:
            locations = ", ".join(path.relative_to(self.root).as_posix() for path in paths[:4])
            raise ConflictError(f"{len(paths)} files claim memory ID {item_id!r}: {locations}. Inspect the copies before retrying.")
        return archived[0]

    def _read_item(self, item_id: str, path: Path) -> KnowledgeRecord | Handoff:
        if not path.stem.isascii() or validate_safe_slug(path.stem, field_name="filename ID") != item_id:
            raise MalformedRecordError(f"Invalid Markdown filename {path.name!r}.")
        raw = safe_read_text(self.root, path, canonical_root=True)
        item: KnowledgeRecord | Handoff
        if path.parent in (self.records_dir, self.archive_records_dir):
            item = KnowledgeRecord.from_markdown(raw, file_path=path)
            archived = item.status in {RecordStatus.ARCHIVED, RecordStatus.RETRACTED}
        else:
            item = Handoff.from_markdown(raw, file_path=path)
            archived = item.status == HandoffStatus.ARCHIVED
        if item.id != item_id:
            raise MalformedRecordError(f"Filename {path.name!r} does not match its frontmatter ID.")
        if path.parent in self._archive_dirs and not archived:
            raise MalformedRecordError(f"Archive file {path.name!r} has a non-archived status.")
        return item

    def _load_items(
        self,
        registry: dict[str, list[Path]],
        directories: tuple[Path, ...],
        errors: list[LoadError],
        *,
        unreliable_archives: set[Path] | None = None,
    ) -> list[KnowledgeRecord | Handoff]:
        items: list[KnowledgeRecord | Handoff] = []
        for item_id, paths in registry.items():
            selected = paths[0]
            if not any(path.parent in directories for path in paths):
                continue
            try:
                selected = self._preferred_path(item_id, paths)
                if len(paths) > 1:
                    errors.append(LoadError(
                        str(selected.relative_to(self.root)),
                        "An archive copy takes precedence over a live copy with the same ID.",
                        "identity",
                    ))
                if selected.parent in directories:
                    items.append(self._read_item(item_id, selected))
            except (ConflictError, MalformedRecordError, SecurityError, StoreError) as exc:
                if unreliable_archives is not None:
                    unreliable_archives.update(path.parent for path in paths if path.parent in self._archive_dirs)
                errors.append(LoadError(
                    str(selected.relative_to(self.root)), str(exc), "security" if isinstance(exc, SecurityError) else "identity",
                ))
        return items

    def load_snapshot(self, *, include_archived: bool = False) -> StoreSnapshot:
        """Load a reconciled view of canonical Markdown."""
        self._verify_approval()
        result = self._journal.read_consistent(lambda: self._read_snapshot(include_archived=include_archived))
        self._verify_approval()
        return result

    def probe_handoffs(self) -> StoreSnapshot:
        """Read only handoff files for early rejection. Never use to admit context."""
        self._verify_approval()
        result = self._journal.read_consistent(lambda: self._read_snapshot(handoffs_only=True))
        self._verify_approval()
        return result

    def _read_snapshot(self, *, include_archived: bool = False, handoffs_only: bool = False) -> StoreSnapshot:
        snap = StoreSnapshot()
        dirs = (self.handoffs_dir, self.archive_handoffs_dir) if handoffs_only else self._item_dirs
        registry = self._item_registry(directories=dirs) if handoffs_only else self._item_registry()
        archived_records: list[KnowledgeRecord] = []
        archived_handoffs: list[Handoff] = []
        unreliable_archives: set[Path] = set()
        for item in self._load_items(registry, dirs, snap.errors, unreliable_archives=unreliable_archives):
            if item.file_path is None:
                raise StoreError(f"Stored item {item.id} has no file path.")
            if isinstance(item, KnowledgeRecord):
                (archived_records if item.file_path.parent == self.archive_records_dir else snap.records).append(item)
            else:
                (archived_handoffs if item.file_path.parent == self.archive_handoffs_dir else snap.handoffs).append(item)
        self._reconcile_legacy(snap, archived_records, archived_handoffs)
        # An unreadable archive can contain the only surviving retirement link
        # for a legacy active item. Do not guess which live IDs it covered.
        if self.archive_records_dir in unreliable_archives:
            snap.records = [record for record in snap.records if record.status not in {RecordStatus.ACTIVE, RecordStatus.DISPUTED}]
            snap.errors.append(LoadError("archive/records", "Record archive history is uncertain. Live records withheld.", "identity"))
        if self.archive_handoffs_dir in unreliable_archives:
            snap.handoffs = [handoff for handoff in snap.handoffs if not self._live(handoff)]
            snap.errors.append(LoadError("archive/handoffs", "Handoff archive history is uncertain. Live handoffs withheld.", "identity"))
        if include_archived:
            snap.archived_records = archived_records
            snap.archived_handoffs = archived_handoffs
        return snap

    @staticmethod
    def _covers_scope(newer: KnowledgeRecord, older: KnowledgeRecord) -> bool:
        return newer.scope != "branch" or (older.scope == "branch" and newer.branch == older.branch)

    @staticmethod
    def _compatible_lineage(newer: KnowledgeRecord | Handoff, older: KnowledgeRecord | Handoff) -> bool:
        if isinstance(newer, KnowledgeRecord) and isinstance(older, KnowledgeRecord):
            return MemoryStore._covers_scope(newer, older) and (
                older.confidence != Confidence.VERIFIED or newer.confidence == Confidence.VERIFIED
            )
        if isinstance(newer, Handoff) and isinstance(older, Handoff):
            return (newer.task, newer.checkout_id, newer.branch) == (older.task, older.checkout_id, older.branch)
        return False

    @staticmethod
    def _live(item: KnowledgeRecord | Handoff) -> bool:
        return item.status in {RecordStatus.ACTIVE, HandoffStatus.OPEN, HandoffStatus.BLOCKED}

    def _lineage(
        self,
        successors: Iterable[KnowledgeRecord | Handoff],
        lookup: Callable[[str], KnowledgeRecord | Handoff | None],
    ) -> Iterator[tuple[str, KnowledgeRecord | Handoff]]:
        pending = deque((item, item.id) for item in successors if item.supersedes)
        visited = {item.id for item, _ in pending}
        while pending:
            successor, source = pending.popleft()
            for target in successor.supersedes:
                if target in visited:
                    continue
                older = lookup(target)
                if older is None or not self._compatible_lineage(successor, older):
                    continue
                visited.add(target)
                pending.append((older, source))
                yield source, older

    def _reconcile_legacy(self, snap: StoreSnapshot, records: list[KnowledgeRecord], handoffs: list[Handoff]) -> None:
        live_records = {record.id: record for record in snap.records}
        live_handoffs = {handoff.id: handoff for handoff in snap.handoffs}
        for items, live in ((records, live_records), (handoffs, live_handoffs)):
            for source, older in self._lineage(items, live.get):
                if not self._live(older):
                    continue
                snap.errors.append(LoadError(older.id, f"Archive item {source} retires a stale live predecessor.", "history"))
                if isinstance(older, KnowledgeRecord):
                    live_records[older.id] = replace(older, status=RecordStatus.SUPERSEDED)
                else:
                    live_handoffs[older.id] = replace(older, status=HandoffStatus.SUPERSEDED)
        snap.records = list(live_records.values())
        snap.handoffs = list(live_handoffs.values())

    def _guard_secrets(self, text: str, *, allow_sensitive: bool) -> None:
        if allow_sensitive:
            return
        hits = scan_for_secrets(text)
        if hits:
            rules = ", ".join(f"{h.rule} ({h.description})" for h in hits)
            raise SecurityError(
                "Refused to store potential secret/credential in memory: "
                f"{rules}. Redact the value first or pass --allow-sensitive if this is a "
                "synthetic placeholder."
            )

    def add_record(
        self,
        *,
        kind: RecordKind,
        title: str,
        body: str = "",
        confidence: Confidence = Confidence.OBSERVED,
        status: RecordStatus = RecordStatus.ACTIVE,
        topic: str | None = None,
        scope: str = "project",
        source: str | None = None,
        agent: str | None = None,
        git_sha: str | None = None,
        branch: str | None = None,
        supersedes: list[str] | None = None,
        conflicts_with: list[str] | None = None,
        tags: list[str] | None = None,
        paths: list[str] | None = None,
        evidence: list[str] | None = None,
        record_id: str | None = None,
        allow_sensitive: bool = False,
        force_supersede: bool = False,
    ) -> KnowledgeRecord:
        """Create and persist a validated knowledge record."""
        clean_title = title.strip()
        if not clean_title:
            raise MalformedRecordError("Record title cannot be empty.")

        clean_body = body.strip()
        combined_text = "\n".join(
            [
                clean_title,
                clean_body,
                *(evidence or []),
                source or "",
            ]
        )
        self._guard_secrets(combined_text, allow_sensitive=allow_sensitive)

        clean_topic = validate_safe_slug(topic, field_name="topic") if topic else None
        clean_supersedes = [validate_safe_slug(x, field_name="supersedes") for x in (supersedes or [])]
        clean_conflicts = [validate_safe_slug(x, field_name="conflicts_with") for x in (conflicts_with or [])]

        self.init()
        with store_lock(self.root):
            self._journal.recover_locked()
            registry = self._item_registry()
            new_id = validate_safe_slug(record_id, field_name="id") if record_id else generate_id("rec")
            if new_id in registry:
                raise ConflictError(f"Record ID {new_id!r} already exists.")

            directories = (self.records_dir, self.archive_records_dir) if clean_supersedes else (self.records_dir,)
            records = [
                item for item in self._load_items(registry, directories, []) if isinstance(item, KnowledgeRecord)
            ]
            live_records = [item for item in records if item.file_path is not None and item.file_path.parent == self.records_dir]
            existing_by_id = {record.id: record for record in records}

            # Validate supersedes references and epistemic override safety
            for target_id in clean_supersedes:
                if target_id == new_id:
                    raise ConflictError("A record cannot supersede itself.")
                if target_id not in existing_by_id:
                    raise NotFoundError(f"Superseded record not found: {target_id!r}")
                target = existing_by_id[target_id]
                if (
                    not force_supersede
                    and target.confidence == Confidence.VERIFIED
                    and CONFIDENCE_RANK[confidence] < CONFIDENCE_RANK[target.confidence]
                ):
                    raise ConflictError(
                        f"Refusing to supersede verified record {target_id!r} with lower-confidence "
                        f"({confidence.value}) record. Re-verify first (--confidence verified) or pass "
                        "--force-supersede to record the dispute explicitly."
                    )

            if status == RecordStatus.ACTIVE and record_id is None and not clean_supersedes and not clean_conflicts:
                wanted_evidence = [item.strip() for item in (evidence or []) if item.strip()]
                wanted_paths = [item.strip() for item in (paths or []) if item.strip()]
                wanted_tags = [item.strip() for item in (tags or []) if item.strip()]
                wanted_scope = scope.strip() or "project"
                wanted_source = source.strip() if source else None
                wanted_agent = agent.strip() if agent else None
                wanted_sha = validate_git_sha(git_sha)
                for existing in live_records:
                    if existing.status != RecordStatus.ACTIVE:
                        continue
                    if (
                        existing.kind == kind
                        and existing.title == clean_title
                        and existing.body == clean_body
                        and existing.topic == clean_topic
                        and existing.confidence == confidence
                        and existing.scope == wanted_scope
                        and existing.source == wanted_source
                        and existing.agent == wanted_agent
                        and existing.git_sha == wanted_sha
                        and existing.branch == branch
                        and list(existing.evidence) == wanted_evidence
                        and list(existing.paths) == wanted_paths
                        and list(existing.tags) == wanted_tags
                        and existing.id not in analyze_records(live_records).superseded_by
                    ):
                        return existing

            now = utc_now_iso()
            rec = KnowledgeRecord(
                id=new_id,
                kind=kind,
                status=status,
                confidence=confidence,
                topic=clean_topic,
                scope=scope.strip() or "project",
                title=clean_title,
                body=clean_body,
                created_at=now,
                updated_at=now,
                source=source.strip() if source else None,
                agent=agent.strip() if agent else None,
                git_sha=validate_git_sha(git_sha),
                branch=branch,
                supersedes=clean_supersedes,
                conflicts_with=clean_conflicts,
                tags=[t.strip() for t in (tags or []) if t.strip()],
                paths=[p.strip() for p in (paths or []) if p.strip()],
                evidence=[e.strip() for e in (evidence or []) if e.strip()],
            )

            # Check for cycle before persisting
            if clean_supersedes:
                trial_graph = analyze_records([*records, rec])
                if trial_graph.cycles:
                    raise ConflictError(
                        f"Cannot supersede records while the chain contains a cycle: {trial_graph.cycles[0]}"
                    )

            target_path = self.records_dir / f"{rec.id}.md"
            changes = [MarkdownChange(target_path, rec.to_markdown())]

            # Mark directly superseded active records in records/ with status=superseded
            for old_id in clean_supersedes:
                old_rec = existing_by_id.get(old_id)
                if (
                    old_rec is not None
                    and old_rec.file_path is not None
                    and old_rec.file_path.parent == self.records_dir
                    and old_rec.status == RecordStatus.ACTIVE
                    and self._covers_scope(rec, old_rec)
                ):
                    old_rec.status = RecordStatus.SUPERSEDED
                    old_rec.updated_at = now
                    changes.append(MarkdownChange(old_rec.file_path, old_rec.to_markdown(), old_rec.file_digest))

            self._journal.commit_locked(changes)
            rec.file_path = target_path
            rec.written = True
            return rec

    def get_item(self, item_id: str) -> KnowledgeRecord | Handoff:
        """Fetch any record or handoff (active or archived) by ID."""
        clean_id = validate_safe_slug(item_id, field_name="id")
        self._verify_approval()
        result = self._journal.read_consistent(lambda: self._get_effective_item(clean_id))
        self._verify_approval()
        return result

    def _get_effective_item(self, item_id: str) -> KnowledgeRecord | Handoff:
        item = self._get_item(item_id)
        if not self._live(item) and item.status != RecordStatus.DISPUTED:
            return item
        archive_dir = self.archive_records_dir if isinstance(item, KnowledgeRecord) else self.archive_handoffs_dir
        if not self._item_paths(archive_dir):
            return item
        snapshot = self._read_snapshot()
        items: Iterable[KnowledgeRecord | Handoff] = snapshot.records if isinstance(item, KnowledgeRecord) else snapshot.handoffs
        for candidate in items:
            if candidate.id == item_id:
                return candidate
        raise ConflictError(f"Cannot establish archive history for {item_id!r}. Check the source store before retrying.")

    def _get_item(
        self,
        item_id: str,
        *,
        registry: dict[str, list[Path]] | None = None,
        for_write: bool = False,
    ) -> KnowledgeRecord | Handoff:
        slots = self._item_registry(item_id) if registry is None else registry
        path = self._preferred_path(item_id, slots.get(item_id, []), for_write=for_write)
        return self._read_item(item_id, path)

    def _retire_predecessors(
        self, item: KnowledgeRecord | Handoff, registry: dict[str, list[Path]]
    ) -> list[MarkdownChange]:
        def lookup(target: str) -> KnowledgeRecord | Handoff | None:
            try:
                return self._get_item(target, registry=registry)
            except NotFoundError:
                return None

        edits = []
        for _, older in self._lineage([item], lookup):
            if not self._live(older) or older.file_path is None:
                continue
            if isinstance(older, KnowledgeRecord):
                older.status = RecordStatus.SUPERSEDED
            else:
                older.status = HandoffStatus.SUPERSEDED
            edits.append(MarkdownChange(older.file_path, older.to_markdown(), older.file_digest))
        return edits

    def archive_item(self, item_id: str, *, reason: str | None = None, retract: bool = False) -> Path:
        """Archive or retract a record or handoff, moving it out of active memory."""
        clean_id = validate_safe_slug(item_id, field_name="id")
        self.init()
        with store_lock(self.root):
            self._journal.recover_locked()
            registry = self._item_registry()
            item = self._get_item(clean_id, registry=registry, for_write=True)
            if item.file_path is None:
                raise StoreError(f"Stored item {clean_id} has no file path.")
            now = utc_now_iso()
            if isinstance(item, KnowledgeRecord):
                item.status = RecordStatus.RETRACTED if retract else RecordStatus.ARCHIVED
                if reason:
                    item.retraction_reason = reason.strip()
                item.updated_at = now
                dest = self.archive_records_dir / f"{item.id}.md"
            else:
                item.status = HandoffStatus.ARCHIVED
                item.updated_at = now
                dest = self.archive_handoffs_dir / f"{item.id}.md"
            if item.file_path.parent == dest.parent:
                dest = item.file_path
                changes = [MarkdownChange(dest, item.to_markdown(), item.file_digest)]
            else:
                changes = [MarkdownChange(dest, item.to_markdown()), MarkdownChange(item.file_path, None, item.file_digest)]
            changes.extend(self._retire_predecessors(item, registry))
            self._journal.commit_locked(changes)
            return dest

    def delete_item(self, item_id: str) -> Path:
        """Permanently delete a single owner-selected record or handoff."""
        clean_id = validate_safe_slug(item_id, field_name="id")
        self.init()
        with store_lock(self.root):
            self._journal.recover_locked()
            registry = self._item_registry()
            item = self._get_item(clean_id, registry=registry, for_write=True)
            if item.file_path is None:
                raise StoreError(f"Stored item {clean_id} has no file path.")
            removed_path = item.file_path
            changes = [MarkdownChange(removed_path, None, item.file_digest)]
            changes.extend(self._retire_predecessors(item, registry))
            self._journal.commit_locked(changes)
            return removed_path

    def add_handoff(
        self,
        *,
        task: str,
        summary: str,
        next_step: str,
        status: HandoffStatus = HandoffStatus.OPEN,
        checkout_id: str | None = None,
        branch: str | None = None,
        head_sha: str | None = None,
        ancestor_sha: str | None = None,
        dirty_count: int = 0,
        worktree_digest: str | None = None,
        staged_commit_seal: str | None = None,
        agent: str | None = None,
        achieved: list[str] | None = None,
        evidence: list[str] | None = None,
        open_work: list[str] | None = None,
        risks: list[str] | None = None,
        related_records: list[str] | None = None,
        paths: list[str] | None = None,
        supersedes: list[str] | None = None,
        body: str = "",
        handoff_id: str | None = None,
        allow_sensitive: bool = False,
    ) -> Handoff:
        """Save a new work continuity handoff checkpoint.

        Automatically supersedes prior OPEN/BLOCKED handoffs for the *same*
        ``(task, checkout_id, branch)`` while preserving parallel tasks untouched.
        """
        clean_task = validate_safe_slug(task, field_name="task")
        clean_summary = summary.strip()
        clean_next = next_step.strip()
        if not clean_summary:
            raise MalformedRecordError("Handoff summary cannot be empty.")
        if not clean_next:
            raise MalformedRecordError("Handoff next_step cannot be empty.")

        combined = "\n".join(
            [
                clean_summary,
                clean_next,
                body,
                *(achieved or []),
                *(evidence or []),
                *(open_work or []),
                *(risks or []),
            ]
        )
        self._guard_secrets(combined, allow_sensitive=allow_sensitive)

        explicit_supersedes = [validate_safe_slug(x, field_name="supersedes") for x in (supersedes or [])]
        clean_related = [validate_safe_slug(x, field_name="related_records") for x in (related_records or [])]

        self.init()
        with store_lock(self.root):
            self._journal.recover_locked()
            registry = self._item_registry()
            now = utc_now_iso()
            new_id = validate_safe_slug(handoff_id, field_name="id") if handoff_id else generate_id("ho")
            if new_id in registry:
                raise ConflictError(f"Handoff ID {new_id!r} already exists.")

            handoffs = [
                item for item in self._load_items(registry, (self.handoffs_dir,), []) if isinstance(item, Handoff)
            ]

            if handoff_id is None and status in {HandoffStatus.OPEN, HandoffStatus.BLOCKED}:
                caller_body = body.strip()
                same_achieved = [item.strip() for item in (achieved or []) if item.strip()]
                same_evidence = [item.strip() for item in (evidence or []) if item.strip()]
                same_open = [item.strip() for item in (open_work or []) if item.strip()]
                same_risks = [item.strip() for item in (risks or []) if item.strip()]
                same_paths = [item.strip() for item in (paths or []) if item.strip()]
                wanted_agent = agent.strip() if agent else None
                wanted_sha = validate_git_sha(head_sha)
                wanted_ancestor = validate_git_sha(ancestor_sha or head_sha)
                expected_body = rendered_handoff_body(
                    Handoff(
                        id="rec-compare",
                        task=clean_task,
                        status=status,
                        summary=clean_summary,
                        next_step=clean_next,
                        created_at=now,
                        updated_at=now,
                        achieved=same_achieved,
                        evidence=same_evidence,
                        open_work=same_open,
                        risks=same_risks,
                        body=caller_body,
                    )
                )
                for prior in handoffs:
                    if prior.body.strip() != expected_body:
                        continue
                    if (
                        prior.task == clean_task
                        and prior.summary == clean_summary
                        and prior.next_step == clean_next
                        and list(prior.achieved) == same_achieved
                        and list(prior.evidence) == same_evidence
                        and list(prior.open_work) == same_open
                        and list(prior.risks) == same_risks
                        and list(prior.paths) == same_paths
                        and list(prior.related_records) == clean_related
                        and prior.checkout_id == checkout_id
                        and prior.branch == branch
                        and prior.head_sha == wanted_sha
                        and prior.ancestor_sha == wanted_ancestor
                        and prior.dirty_count == max(0, dirty_count)
                        and prior.worktree_digest == worktree_digest
                        and prior.staged_commit_seal == staged_commit_seal
                        and prior.agent == wanted_agent
                        and prior.status == status
                    ):
                        return prior

            auto_superseded: list[Handoff] = []
            for prior in handoffs:
                if (
                    status in {HandoffStatus.OPEN, HandoffStatus.BLOCKED, HandoffStatus.COMPLETED}
                    and prior.task == clean_task
                    and prior.checkout_id == checkout_id
                    and prior.branch == branch
                    and prior.status in {HandoffStatus.OPEN, HandoffStatus.BLOCKED}
                ):
                    auto_superseded.append(prior)

            merged_supersedes = list(dict.fromkeys([*explicit_supersedes, *(p.id for p in auto_superseded)]))

            ho = Handoff(
                id=new_id,
                task=clean_task,
                status=status,
                summary=clean_summary,
                next_step=clean_next,
                created_at=now,
                updated_at=now,
                checkout_id=checkout_id,
                branch=branch,
                head_sha=validate_git_sha(head_sha),
                ancestor_sha=validate_git_sha(ancestor_sha or head_sha),
                dirty_count=max(0, dirty_count),
                worktree_digest=worktree_digest,
                staged_commit_seal=staged_commit_seal,
                agent=agent.strip() if agent else None,
                achieved=[x.strip() for x in (achieved or []) if x.strip()],
                evidence=[x.strip() for x in (evidence or []) if x.strip()],
                open_work=[x.strip() for x in (open_work or []) if x.strip()],
                risks=[x.strip() for x in (risks or []) if x.strip()],
                related_records=clean_related,
                paths=[x.strip() for x in (paths or []) if x.strip()],
                supersedes=merged_supersedes,
                body=body.strip(),
            )
            target_path = self.handoffs_dir / f"{ho.id}.md"
            changes = [MarkdownChange(target_path, ho.to_markdown())]

            for prior in auto_superseded:
                if prior.file_path is not None:
                    prior.status = HandoffStatus.SUPERSEDED
                    prior.updated_at = now
                    changes.append(MarkdownChange(prior.file_path, prior.to_markdown(), prior.file_digest))

            self._journal.commit_locked(changes)
            ho.file_path = target_path
            ho.written = True
            return ho

    def search_records(
        self,
        *,
        query: str | None = None,
        kind: RecordKind | None = None,
        topic: str | None = None,
        tag: str | None = None,
        scope: str | None = None,
        branch: str | None = None,
        include_superseded: bool = False,
        include_archived: bool = False,
        limit: int = 20,
    ) -> list[tuple[KnowledgeRecord, str]]:
        """Search a fresh canonical snapshot for ``(record, effective_status)`` pairs."""
        # Archived records are needed for dependency lineage, but only returned on request.
        snap = self.load_snapshot(include_archived=True)
        records = records_for_branch(snap.records, branch)
        archived = records_for_branch(snap.archived_records, branch)
        graph = analyze_records([*records, *archived])

        pool: list[tuple[KnowledgeRecord, str]] = []
        for rec in records:
            eff = "superseded" if rec.id in graph.superseded_by else rec.status.value
            if not include_superseded and eff == "superseded":
                continue
            if not include_archived and rec.status in {RecordStatus.ARCHIVED, RecordStatus.RETRACTED}:
                continue
            pool.append((rec, eff))
        if include_archived:
            for rec in archived:
                pool.append((rec, rec.status.value))

        terms = query_terms(query)
        scored: list[tuple[bool, int, int, float, KnowledgeRecord, str]] = []
        for rec, eff in pool:
            if kind is not None and rec.kind != kind:
                continue
            if topic is not None and rec.topic != topic:
                continue
            if tag is not None and normalized(tag) not in {normalized(t) for t in rec.tags}:
                continue
            if scope is not None and rec.scope != scope:
                continue

            score = CONFIDENCE_RANK[rec.confidence] * 2
            if eff == "active":
                score += 5
            exact, hits, weight = lexical_score(rec, terms)
            if hits < len(terms):
                continue
            scored.append((exact, weight, score, chronological_rank(rec.updated_at), rec, eff))

        scored.sort(key=lambda item: (*item[:4], item[4].id), reverse=True)
        return [(rec, eff) for _, _, _, _, rec, eff in scored[: max(1, limit)]]

    def rebuild_index(self) -> Path:
        """Rebuild the derived cache index strictly from source-of-truth Markdown files."""
        self.init()
        with store_lock(self.root):
            self._journal.recover_locked()
            return self._rebuild_index_locked()

    def _rebuild_index_locked(self) -> Path:
        snap = self._read_snapshot(include_archived=True)
        graph = analyze_records(snap.records)
        payload: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "derived_cache": True,
            "generated_at": utc_now_iso(),
            "project_id": self.project_id,
            "counts": {
                "active_records": len(graph.active_records),
                "total_records": len(snap.records),
                "archived_records": len(snap.archived_records),
                "handoffs": len(snap.handoffs),
                "archived_handoffs": len(snap.archived_handoffs),
                "load_errors": len(snap.errors),
                "conflicts": len(graph.conflicts),
            },
            "records": [
                {
                    "id": r.id,
                    "kind": r.kind.value,
                    "status": r.status.value,
                    "effective_status": "superseded" if r.id in graph.superseded_by else r.status.value,
                    "superseded_by": graph.superseded_by.get(r.id),
                    "confidence": r.confidence.value,
                    "updated_at": r.updated_at,
                }
                for r in snap.records
            ],
            "handoffs": [
                {
                    "id": h.id,
                    "status": h.status.value,
                    "branch": h.branch,
                    "checkout_id": h.checkout_id,
                    "head_sha": h.head_sha,
                    "updated_at": h.updated_at,
                }
                for h in snap.handoffs
            ],
        }
        index_path = self.cache_dir / "index.json"
        return atomic_write_text(
            self.root,
            index_path,
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        )

    def export_bundle(self, output_path: Path, *, fmt: str = "json") -> Path:
        """Export all source-of-truth records and handoffs in an open, portable format."""
        self._verify_approval()
        requested = output_path.expanduser()
        if requested.is_symlink():
            raise SecurityError(f"Refusing to export through a symlink: {output_path}")
        out = requested.resolve()
        if any(out.is_relative_to(directory) for directory in (self.records_dir, self.handoffs_dir, self.root / "archive")):
            raise SecurityError("Export destination is inside a canonical memory directory.")

        if fmt == "json":
            snap = self.load_snapshot(include_archived=True)
            graph = analyze_records(snap.records)
            bundle = {
                "schema_version": SCHEMA_VERSION,
                "exported_at": utc_now_iso(),
                "project_id": self.project_id,
                "records": [r.to_dict() for r in snap.records],
                "archived_records": [r.to_dict() for r in snap.archived_records],
                "handoffs": [h.to_dict() for h in snap.handoffs],
                "archived_handoffs": [h.to_dict() for h in snap.archived_handoffs],
                "superseded_by": graph.superseded_by,
                "load_errors": [{"path": e.path, "error": e.error, "kind": e.kind} for e in snap.errors],
            }
            out.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(out.parent, out, json.dumps(bundle, indent=2, ensure_ascii=False) + "\n")
            return out

        if fmt == "markdown-dir":
            if out.exists() and any(out.iterdir()):
                raise ConflictError(f"Export directory already exists and is not empty: {out}")
            if not self.root.exists():
                out.mkdir(parents=True, exist_ok=True)
                return out
            with store_lock(self.root):
                self._journal.recover_locked()
                snap = self._read_snapshot(include_archived=True)
                problem = next((error for error in snap.errors if error.kind != "history"), None)
                if problem is not None:
                    raise ConflictError(f"Cannot export a complete Markdown backup. Check {problem.path!r} in the source store.")
                out.mkdir(parents=True, exist_ok=True)
                items: list[KnowledgeRecord | Handoff] = [
                    *snap.records, *snap.handoffs, *snap.archived_records, *snap.archived_handoffs,
                ]
                for item in items:
                    path = item.file_path
                    if path is None:
                        raise StoreError(f"Stored item {item.id} has no file path.")
                    self._verify_approval()
                    raw = safe_read_text(self.root, path, canonical_root=True)
                    self._verify_approval()
                    if hashlib.sha256(raw.encode("utf-8")).hexdigest() != item.file_digest:
                        raise ConflictError(f"Memory file {path.name!r} changed during export. Retry after checking it.")
                    atomic_write_text(out, out / path.relative_to(self.root), raw)
            return out

        raise StoreError(f"Unsupported export format: {fmt!r} (choose 'json' or 'markdown-dir').")
