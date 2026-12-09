"""Domain models and strict schema validation for StateLore records and handoffs."""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any

from statelore import SCHEMA_VERSION
from statelore.errors import MalformedRecordError, SecurityError
from statelore.frontmatter import FrontmatterDict, dump_document, parse_document
from statelore.git_info import validate_git_sha
from statelore.paths import validate_safe_slug


class RecordKind(StrEnum):
    """Epistemic classification for durable knowledge records."""

    FACT = "fact"
    DECISION = "decision"
    HYPOTHESIS = "hypothesis"
    NEGATIVE_RESULT = "negative_result"
    ERROR = "error"
    HISTORICAL = "historical"


class RecordStatus(StrEnum):
    """Lifecycle status of a knowledge record."""

    ACTIVE = "active"
    SUPERSEDED = "superseded"
    DISPUTED = "disputed"
    RETRACTED = "retracted"
    ARCHIVED = "archived"


class Confidence(StrEnum):
    """Verification strength of a knowledge record."""

    VERIFIED = "verified"
    OBSERVED = "observed"
    TENTATIVE = "tentative"


class HandoffStatus(StrEnum):
    """Lifecycle status of a work continuity handoff."""

    OPEN = "open"
    BLOCKED = "blocked"
    COMPLETED = "completed"
    SUPERSEDED = "superseded"
    ARCHIVED = "archived"


CONFIDENCE_RANK: dict[Confidence, int] = {
    Confidence.TENTATIVE: 1,
    Confidence.OBSERVED: 2,
    Confidence.VERIFIED: 3,
}


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# A few minutes of clock skew is not a future-dated record.
FUTURE_TIMESTAMP_SKEW = timedelta(minutes=10)


def parse_timestamp(value: str) -> datetime:
    """Parse an ISO-8601 timestamp, including a trailing ``Z``, as UTC."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def timestamp_is_future(value: str, *, now: datetime | None = None) -> bool:
    """Return True when ``value`` is later than now plus a small clock skew."""
    current = now or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    try:
        parsed = parse_timestamp(value)
    except ValueError:
        return False
    return parsed > current.astimezone(UTC) + FUTURE_TIMESTAMP_SKEW


def chronological_rank(value: str, *, now: datetime | None = None) -> float:
    """Return a UTC sort key. A far-future stamp does not outrank the present."""
    current = now or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    current = current.astimezone(UTC)
    try:
        parsed = parse_timestamp(value)
    except ValueError:
        return 0.0
    if parsed > current + FUTURE_TIMESTAMP_SKEW:
        return float("-inf")
    return parsed.timestamp()


def generate_id(prefix: str) -> str:
    """Generate a sortable, collision-resistant record/handoff identifier."""
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    suffix = secrets.token_hex(4)
    return f"{prefix}-{stamp}-{suffix}"


def _require_str(meta: FrontmatterDict, key: str, *, allow_empty: bool = False) -> str:
    val = meta.get(key)
    if not isinstance(val, str):
        raise MalformedRecordError(f"Field {key!r} must be a string.")
    if not allow_empty and not val.strip():
        raise MalformedRecordError(f"Field {key!r} cannot be empty.")
    return val.strip()


def _optional_str(meta: FrontmatterDict, key: str) -> str | None:
    val = meta.get(key)
    if val is None:
        return None
    if not isinstance(val, str):
        raise MalformedRecordError(f"Field {key!r} must be a string or null.")
    cleaned = val.strip()
    return cleaned if cleaned else None


def _string_list(meta: FrontmatterDict, key: str) -> list[str]:
    val = meta.get(key)
    if val is None:
        return []
    if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
        raise MalformedRecordError(f"Field {key!r} must be a list of strings.")
    return [x.strip() for x in val if x.strip()]


def _validate_iso_timestamp(value: str, field_name: str) -> str:
    try:
        parse_timestamp(value)
    except ValueError as exc:
        raise MalformedRecordError(f"Field {field_name!r} is not a valid ISO-8601 timestamp: {value!r}") from exc
    return value


@dataclass
class KnowledgeRecord:
    """A durable, provenance-bearing piece of project or domain knowledge."""

    id: str
    kind: RecordKind
    status: RecordStatus
    confidence: Confidence
    title: str
    body: str
    created_at: str
    updated_at: str
    topic: str | None = None
    scope: str = "project"
    source: str | None = None
    agent: str | None = None
    git_sha: str | None = None
    branch: str | None = None
    supersedes: list[str] = field(default_factory=list)
    conflicts_with: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    retraction_reason: str | None = None
    schema_version: int = SCHEMA_VERSION
    file_path: Path | None = None
    written: bool = field(default=False, repr=False, compare=False)
    file_digest: str | None = field(default=None, repr=False, compare=False)

    def to_markdown(self) -> str:
        """Serialize record to Markdown with strict YAML-subset frontmatter."""
        meta: FrontmatterDict = {
            "schema_version": self.schema_version,
            "id": self.id,
            "type": "record",
            "kind": self.kind.value,
            "status": self.status.value,
            "confidence": self.confidence.value,
            "topic": self.topic,
            "scope": self.scope,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "source": self.source,
            "agent": self.agent,
            "git_sha": self.git_sha,
            "branch": self.branch,
            "supersedes": list(self.supersedes),
            "conflicts_with": list(self.conflicts_with),
            "tags": list(self.tags),
            "paths": list(self.paths),
            "evidence": list(self.evidence),
            "retraction_reason": self.retraction_reason,
        }
        return dump_document(meta, self.body)

    def to_dict(self) -> dict[str, Any]:
        """Serialize record to a JSON-compatible dictionary."""
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "type": "record",
            "kind": self.kind.value,
            "status": self.status.value,
            "confidence": self.confidence.value,
            "topic": self.topic,
            "scope": self.scope,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "source": self.source,
            "agent": self.agent,
            "git_sha": self.git_sha,
            "branch": self.branch,
            "supersedes": list(self.supersedes),
            "conflicts_with": list(self.conflicts_with),
            "tags": list(self.tags),
            "paths": list(self.paths),
            "evidence": list(self.evidence),
            "retraction_reason": self.retraction_reason,
            "body": self.body,
        }

    @classmethod
    def from_markdown(cls, text: str, *, file_path: Path | None = None) -> KnowledgeRecord:
        """Parse and strictly validate a ``KnowledgeRecord`` from Markdown."""
        meta, body = parse_document(text)
        doc_type = _require_str(meta, "type")
        if doc_type != "record":
            raise MalformedRecordError(f"Expected type='record', got {doc_type!r}.")

        sv = meta.get("schema_version")
        if not isinstance(sv, int) or isinstance(sv, bool) or sv != SCHEMA_VERSION:
            raise MalformedRecordError(f"Unsupported schema_version: {sv!r} (expected {SCHEMA_VERSION}).")

        rec_id = validate_safe_slug(_require_str(meta, "id"), field_name="id")

        try:
            kind = RecordKind(_require_str(meta, "kind"))
        except ValueError as exc:
            raise MalformedRecordError(f"Invalid record kind: {meta.get('kind')!r}") from exc
        try:
            status = RecordStatus(_require_str(meta, "status"))
        except ValueError as exc:
            raise MalformedRecordError(f"Invalid record status: {meta.get('status')!r}") from exc
        try:
            confidence = Confidence(_require_str(meta, "confidence"))
        except ValueError as exc:
            raise MalformedRecordError(f"Invalid confidence: {meta.get('confidence')!r}") from exc

        topic = _optional_str(meta, "topic")
        if topic is not None:
            topic = validate_safe_slug(topic, field_name="topic")

        supersedes = [validate_safe_slug(x, field_name="supersedes") for x in _string_list(meta, "supersedes")]
        conflicts_with = [validate_safe_slug(x, field_name="conflicts_with") for x in _string_list(meta, "conflicts_with")]

        try:
            git_sha = validate_git_sha(_optional_str(meta, "git_sha"))
        except SecurityError as exc:
            raise MalformedRecordError(str(exc)) from exc

        return cls(
            schema_version=sv,
            id=rec_id,
            kind=kind,
            status=status,
            confidence=confidence,
            topic=topic,
            scope=_optional_str(meta, "scope") or "project",
            title=_require_str(meta, "title"),
            created_at=_validate_iso_timestamp(_require_str(meta, "created_at"), "created_at"),
            updated_at=_validate_iso_timestamp(_require_str(meta, "updated_at"), "updated_at"),
            source=_optional_str(meta, "source"),
            agent=_optional_str(meta, "agent"),
            git_sha=git_sha,
            branch=_optional_str(meta, "branch"),
            supersedes=supersedes,
            conflicts_with=conflicts_with,
            tags=_string_list(meta, "tags"),
            paths=_string_list(meta, "paths"),
            evidence=_string_list(meta, "evidence"),
            retraction_reason=_optional_str(meta, "retraction_reason"),
            body=body.strip(),
            file_path=file_path,
            file_digest=hashlib.sha256(text.encode("utf-8")).hexdigest() if file_path is not None else None,
        )


@dataclass
class Handoff:
    """A work-continuity checkpoint for resuming or transferring a task."""

    id: str
    task: str
    status: HandoffStatus
    summary: str
    next_step: str
    created_at: str
    updated_at: str
    checkout_id: str | None = None
    branch: str | None = None
    head_sha: str | None = None
    ancestor_sha: str | None = None
    dirty_count: int = 0
    worktree_digest: str | None = field(default=None, kw_only=True)
    staged_commit_seal: str | None = field(default=None, kw_only=True)
    agent: str | None = None
    achieved: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    open_work: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    related_records: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    supersedes: list[str] = field(default_factory=list)
    body: str = ""
    schema_version: int = SCHEMA_VERSION
    file_path: Path | None = None
    written: bool = field(default=False, repr=False, compare=False)
    file_digest: str | None = field(default=None, repr=False, compare=False)

    def to_markdown(self) -> str:
        """Serialize handoff to Markdown with strict YAML-subset frontmatter."""
        meta: FrontmatterDict = {
            "schema_version": self.schema_version,
            "id": self.id,
            "type": "handoff",
            "task": self.task,
            "status": self.status.value,
            "summary": self.summary,
            "next_step": self.next_step,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "checkout_id": self.checkout_id,
            "branch": self.branch,
            "head_sha": self.head_sha,
            "ancestor_sha": self.ancestor_sha,
            "dirty_count": self.dirty_count,
            "agent": self.agent,
            "achieved": list(self.achieved),
            "evidence": list(self.evidence),
            "open_work": list(self.open_work),
            "risks": list(self.risks),
            "related_records": list(self.related_records),
            "paths": list(self.paths),
            "supersedes": list(self.supersedes),
        }
        if self.worktree_digest:
            meta["worktree_digest"] = self.worktree_digest
        if self.staged_commit_seal:
            meta["staged_commit_seal"] = self.staged_commit_seal
        return dump_document(meta, rendered_handoff_body(self))

    def to_dict(self) -> dict[str, Any]:
        """Serialize handoff to a JSON-compatible dictionary."""
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "type": "handoff",
            "task": self.task,
            "status": self.status.value,
            "summary": self.summary,
            "next_step": self.next_step,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "checkout_id": self.checkout_id,
            "branch": self.branch,
            "head_sha": self.head_sha,
            "ancestor_sha": self.ancestor_sha,
            "dirty_count": self.dirty_count,
            "agent": self.agent,
            "achieved": list(self.achieved),
            "evidence": list(self.evidence),
            "open_work": list(self.open_work),
            "risks": list(self.risks),
            "related_records": list(self.related_records),
            "paths": list(self.paths),
            "supersedes": list(self.supersedes),
            "body": self.body,
        }

    @classmethod
    def from_markdown(cls, text: str, *, file_path: Path | None = None) -> Handoff:
        """Parse and strictly validate a ``Handoff`` from Markdown."""
        meta, body = parse_document(text)
        doc_type = _require_str(meta, "type")
        if doc_type != "handoff":
            raise MalformedRecordError(f"Expected type='handoff', got {doc_type!r}.")

        sv = meta.get("schema_version")
        if not isinstance(sv, int) or isinstance(sv, bool) or sv != SCHEMA_VERSION:
            raise MalformedRecordError(f"Unsupported schema_version: {sv!r} (expected {SCHEMA_VERSION}).")

        ho_id = validate_safe_slug(_require_str(meta, "id"), field_name="id")
        task = validate_safe_slug(_require_str(meta, "task"), field_name="task")
        try:
            status = HandoffStatus(_require_str(meta, "status"))
        except ValueError as exc:
            raise MalformedRecordError(f"Invalid handoff status: {meta.get('status')!r}") from exc

        dirty_val = meta.get("dirty_count", 0)
        if not isinstance(dirty_val, int) or isinstance(dirty_val, bool) or dirty_val < 0:
            raise MalformedRecordError(f"Invalid dirty_count: {dirty_val!r}")

        recorded_digest = _optional_str(meta, "worktree_digest")
        if recorded_digest is not None and (
            not recorded_digest.startswith("sha256-v1:") or len(recorded_digest) != 74
            or any(ch not in "0123456789abcdef" for ch in recorded_digest[10:])
        ):
            raise MalformedRecordError("Invalid worktree evidence digest.")

        seal = _optional_str(meta, "staged_commit_seal")
        if seal is not None and (
            not seal.startswith("sha256-v1:") or len(seal) not in {74, 139}
            or any(
                len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest)
                for digest in seal[10:].split(":")
            )
        ):
            raise MalformedRecordError("Invalid staged commit evidence digest.")

        try:
            head_sha = validate_git_sha(_optional_str(meta, "head_sha"))
            ancestor_sha = validate_git_sha(_optional_str(meta, "ancestor_sha"))
        except SecurityError as exc:
            raise MalformedRecordError(str(exc)) from exc

        supersedes = [validate_safe_slug(x, field_name="supersedes") for x in _string_list(meta, "supersedes")]
        related = [validate_safe_slug(x, field_name="related_records") for x in _string_list(meta, "related_records")]

        return cls(
            schema_version=sv,
            id=ho_id,
            task=task,
            status=status,
            summary=_require_str(meta, "summary"),
            next_step=_require_str(meta, "next_step"),
            created_at=_validate_iso_timestamp(_require_str(meta, "created_at"), "created_at"),
            updated_at=_validate_iso_timestamp(_require_str(meta, "updated_at"), "updated_at"),
            checkout_id=_optional_str(meta, "checkout_id"),
            branch=_optional_str(meta, "branch"),
            head_sha=head_sha,
            ancestor_sha=ancestor_sha,
            dirty_count=dirty_val,
            worktree_digest=recorded_digest,
            staged_commit_seal=seal,
            agent=_optional_str(meta, "agent"),
            achieved=_string_list(meta, "achieved"),
            evidence=_string_list(meta, "evidence"),
            open_work=_string_list(meta, "open_work"),
            risks=_string_list(meta, "risks"),
            related_records=related,
            paths=_string_list(meta, "paths"),
            supersedes=supersedes,
            body=body.strip(),
            file_path=file_path,
            file_digest=hashlib.sha256(text.encode("utf-8")).hexdigest() if file_path is not None else None,
        )


def rendered_handoff_body(handoff: Handoff) -> str:
    """Return the body that will be stored. An empty body becomes the section template."""
    supplied = handoff.body.strip()
    if supplied:
        return supplied
    sections: list[str] = [f"# Handoff: {handoff.task}", "", f"**Summary:** {handoff.summary}"]
    if handoff.achieved:
        sections.extend(["", "## Achieved", *[f"- {item}" for item in handoff.achieved]])
    if handoff.evidence:
        sections.extend(["", "## Verification & Evidence", *[f"- {item}" for item in handoff.evidence]])
    if handoff.open_work:
        sections.extend(["", "## Open Work", *[f"- {item}" for item in handoff.open_work]])
    sections.extend(["", "## Next Step", f"- {handoff.next_step}"])
    if handoff.risks:
        sections.extend(["", "## Risks & Blockers", *[f"- {item}" for item in handoff.risks]])
    return "\n".join(sections)
