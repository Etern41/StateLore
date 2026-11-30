"""Exercise storage decision gates against disposable synthetic databases."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmarks import canonical_sqlite

from statelore.errors import StateLoreError
from statelore.model import Confidence, KnowledgeRecord, RecordKind, RecordStatus
from statelore.store import MemoryStore

STAMP = "2026-01-01T00:00:00Z"


def note(identity: str) -> KnowledgeRecord:
    return KnowledgeRecord(
        id=identity, kind=RecordKind.FACT, status=RecordStatus.ACTIVE, confidence=Confidence.OBSERVED,
        title=identity, body="Synthetic validation fixture", created_at=STAMP, updated_at=STAMP,
    )


def admit(operation: Callable[[], object]) -> str:
    try:
        operation()
    except StateLoreError as exc:
        return type(exc).__name__
    return "accepted"


def run(scratch: Path) -> dict[str, object]:
    def database(name: str) -> canonical_sqlite.SqliteAuthority:
        return canonical_sqlite.SqliteAuthority(scratch / name, "fixture")

    truncated = database("truncated")
    truncated.put(note("rec-original"))
    truncated.path.write_bytes(b"")
    empty_write = admit(lambda: truncated.put(note("rec-later")))
    empty_ids = [record.id for record in truncated.load_snapshot().records] if empty_write == "accepted" else []

    original, alternate = database("original"), database("alternate")
    original.put(note("rec-original"))
    alternate.put(note("rec-alternate"))
    original.path.write_bytes(alternate.path.read_bytes())
    replacement = admit(lambda: original.get_item("rec-alternate"))

    legacy = MemoryStore(scratch / "legacy", "fixture")
    older = legacy.add_record(kind=RecordKind.FACT, title="Old contract", record_id="rec-old")
    if older.file_path is None:
        raise RuntimeError("The legacy fixture did not produce a Markdown file")
    original_record = older.file_path.read_bytes()
    newer = legacy.add_record(kind=RecordKind.FACT, title="New contract", supersedes=[older.id])
    legacy.archive_item(newer.id, retract=True)
    older.file_path.write_bytes(original_record)
    legacy_status = next(record.status.value for record in legacy.load_snapshot().records if record.id == older.id)
    legacy_import = admit(lambda: database("legacy-database").import_from(legacy))

    checkpoints = MemoryStore(scratch / "checkpoints", "fixture")
    saved = checkpoints.add_handoff(task="docs", summary="Prepared", next_step="Review", checkout_id="chk-original", branch="main")
    scoped = database("scoped")
    scoped.import_from(checkpoints)
    exchange = scoped.export_markdown(scratch / "exchange")
    (exchange / "handoffs" / f"{saved.id}.md").write_text(
        replace(saved, checkout_id="chk-other", branch="other").to_markdown(), encoding="utf-8", newline="",
    )
    scope_import = admit(lambda: scoped.import_from(MemoryStore(exchange, "fixture")))

    missing = MemoryStore(scratch / "not-a-source", "fixture")
    missing_import = admit(lambda: database("missing").import_from(missing))
    return {
        "zero_byte_existing_database": {"next_write": empty_write, "readable_ids_after_write": empty_ids},
        "replacement_database_same_project": replacement,
        "valid_legacy_archive_lineage": {"markdown_effective_status": legacy_status, "sqlite_import": legacy_import},
        "current_export_handoff_scope_change": scope_import,
        "nonexistent_markdown_source": missing_import,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    module = Path(canonical_sqlite.__file__).read_bytes()
    with TemporaryDirectory(prefix="statelore-gate-s-") as temporary:
        results = run(Path(temporary))
    document = {"sqlite_prototype_sha256": hashlib.sha256(module).hexdigest(), **canonical_sqlite.sqlite_features(), "cases": results}
    args.out.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
