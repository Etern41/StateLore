"""Recover interrupted Markdown mutations under the store lock."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Any, TypeVar

from statelore.errors import ConflictError, SecurityError, StateLoreError, StoreError
from statelore.paths import normalize_portable_path, validate_safe_slug
from statelore.safe_fs import DEFAULT_MAX_READ_BYTES, atomic_write_text, safe_read_text, safe_unlink, store_lock

_MAX_BYTES = 8 * 1024 * 1024
_ITEM_DIRS = {("records",), ("handoffs",), ("archive", "records"), ("archive", "handoffs")}
_T = TypeVar("_T")


@dataclass(frozen=True)
class _Edit:
    path: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class MarkdownChange:
    path: Path
    contents: str | None
    before_digest: str | None = None


def _digest(text: str | None) -> str | None:
    return None if text is None else hashlib.sha256(text.encode("utf-8")).hexdigest()


class StoreJournal:
    """Publish intent before mutations and a clean generation after them."""

    def __init__(self, root: Path, journal_dir: Path | None, verify_authority: Callable[[], None]) -> None:
        self.root = root
        self.directory = root if journal_dir is None else journal_dir
        self.external = journal_dir is not None
        filename = ".transaction.json" if journal_dir is None else f"{_digest(normalize_portable_path(root))}.json"
        self.path = self.directory / filename
        self.marker = root / ".transaction.json"
        self.verify_authority = verify_authority

    def _item_path(self, relative: str) -> Path:
        item = PurePosixPath(relative)
        if item.parts[:-1] not in _ITEM_DIRS or item.suffix.casefold() != ".md" or item.as_posix() != relative:
            raise SecurityError("Store transaction contains a path outside its Markdown item directories.")
        if not item.stem.isascii() or validate_safe_slug(item.stem, field_name="transaction item ID") != item.stem.casefold():
            raise SecurityError("Store transaction contains an invalid Markdown file name.")
        return self.root.joinpath(*item.parts)

    @staticmethod
    def _read_document(directory: Path, path: Path) -> dict[str, Any] | None:
        try:
            path.lstat()
        except FileNotFoundError:
            return None
        try:
            data = json.loads(safe_read_text(directory, path, max_bytes=_MAX_BYTES))
            if not isinstance(data, dict):
                raise ValueError("invalid transaction document")
            generation = data["generation"]
            if data["version"] != 1 or uuid.UUID(hex=generation).hex != generation:
                raise ValueError("invalid version or generation")
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError) as exc:
            raise StoreError("Store transaction is malformed. Preserve the journal and check the store before retrying.") from exc
        return data

    def _state(self) -> tuple[str, list[_Edit], tuple[int, int] | None]:
        data = self._read_document(self.root, self.marker)
        if data is None:
            return "legacy", [], None
        generation = str(data["generation"])
        if data.get("external_pending") is True:
            intent = self._read_document(self.directory, self.path) if self.external else None
            if not intent or intent["generation"] != generation or not intent.get("edits"):
                latest = self._read_document(self.root, self.marker)
                if latest and not latest.get("external_pending") and not latest.get("edits"):
                    return str(latest["generation"]), [], None
                raise StoreError("A connected-store write is pending. Reopen it from the operator profile that began the write.")
            data = intent
        elif self.external and data.get("edits"):
            raise StoreError("A local-store write is pending. Reopen it from the original user store before connecting this directory.")

        try:
            edits = [_Edit(**entry) for entry in data.get("edits", [])]
            for edit in edits:
                self._item_path(edit.path)
                if edit.before is not None and (not isinstance(edit.before, str) or len(edit.before) != 64):
                    raise ValueError("invalid edit preimage")
                self._validate_content(edit.after)
            if len({edit.path.casefold() for edit in edits}) != len(edits):
                raise ValueError("duplicate edit")
            identity = tuple(data.get("root_identity", ()))
            if edits and (len(identity) != 2 or any(type(value) is not int for value in identity)):
                raise ValueError("invalid store identity")
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError) as exc:
            raise StoreError("Store transaction is malformed. Preserve the journal and check the store before retrying.") from exc
        return generation, edits, (identity[0], identity[1]) if edits else None

    @staticmethod
    def _validate_content(content: object) -> None:
        if content is not None and (not isinstance(content, str) or len(content.encode("utf-8")) > DEFAULT_MAX_READ_BYTES):
            raise StoreError("A Markdown item exceeds the store file size limit.")

    def _file_digest(self, path: Path) -> str | None:
        try:
            path.lstat()
        except FileNotFoundError:
            return None
        return _digest(safe_read_text(self.root, path))

    def _identity(self) -> tuple[int, int]:
        stat = self.root.stat()
        return stat.st_dev, stat.st_ino

    @staticmethod
    def _publish(directory: Path, path: Path, document: dict[str, object]) -> None:
        content = json.dumps({"version": 1, **document}, ensure_ascii=False, separators=(",", ":"))
        if len(content.encode("utf-8")) > _MAX_BYTES:
            raise StoreError("Store transaction exceeds the journal size limit. Save smaller changes.")
        atomic_write_text(directory, path, content)

    def _apply(self, generation: str, edits: list[_Edit], identity: tuple[int, int] | None) -> None:
        self.verify_authority()
        if identity != self._identity():
            raise ConflictError("The store directory changed after the transaction began. Preserve the journal and check the store.")
        pending = []
        for edit in edits:
            path = self._item_path(edit.path)
            known = self._file_digest(path)
            if known == _digest(edit.after):
                continue
            if known != edit.before:
                raise ConflictError(f"Store item {edit.path} changed during recovery. Preserve the journal and check the store.")
            pending.append((path, edit.after))
        # The retired, write-only cache may hold pre-transaction metadata.
        index = self.root / "cache" / "index.json"
        if index.exists() and not index.is_symlink():
            safe_unlink(self.root, index)
        for path, after in pending:
            self.verify_authority()
            if after is None:
                try:
                    safe_unlink(self.root, path)
                except OSError as exc:
                    raise StoreError(f"Cannot remove store item {path.name}: {exc}") from exc
            else:
                atomic_write_text(self.root, path, after)
        self.verify_authority()
        self._publish(self.root, self.marker, {"generation": generation})
        if self.external:
            with suppress(OSError, StoreError, SecurityError):
                safe_unlink(self.directory, self.path)

    def recover_locked(self) -> None:
        self.verify_authority()
        generation, edits, identity = self._state()
        if edits:
            self._apply(generation, edits, identity)

    def has_pending_write(self) -> bool:
        data = self._read_document(self.root, self.marker)
        return bool(data and (data.get("edits") or data.get("external_pending")))

    def commit_locked(self, changes: list[MarkdownChange]) -> None:
        self.verify_authority()
        entries = []
        for change in changes:
            relative = change.path.relative_to(self.root).as_posix()
            self._item_path(relative)
            self._validate_content(change.contents)
            if self._file_digest(change.path) != change.before_digest:
                raise ConflictError(f"Store item {relative} was edited before the transaction. Retry after checking the file.")
            entries.append(_Edit(relative, change.before_digest, change.contents))
        if len({entry.path.casefold() for entry in entries}) != len(entries):
            raise ConflictError("Store transaction contains multiple edits to one Markdown path.")
        generation = uuid.uuid4().hex
        identity = self._identity()
        document: dict[str, object] = {"generation": generation, "root_identity": identity, "edits": [asdict(edit) for edit in entries]}
        self._publish(self.directory, self.path, document)
        if self.external:
            self.verify_authority()
            self._publish(self.root, self.marker, {"generation": generation, "external_pending": True})
        self._apply(generation, entries, identity)

    def read_consistent(self, read: Callable[[], _T]) -> _T:
        for _ in range(3):
            generation, edits, _identity = self._state()
            if edits:
                self.verify_authority()
                with store_lock(self.root):
                    self.recover_locked()
                continue
            try:
                result = read()
            except StateLoreError:
                current, pending, _identity = self._state()
                if current == generation and not pending:
                    raise
                continue
            current, pending, _identity = self._state()
            if current == generation and not pending:
                return result
        raise StoreError("The store changed during recovery. Retry after the current write finishes.")
