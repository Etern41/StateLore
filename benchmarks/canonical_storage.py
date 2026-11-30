"""Compare canonical storage on synthetic data with the exact source on PYTHONPATH."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

from benchmarks.rc_performance import FIXED_TIME, SEED, directory_size, save_report, summarize, timed_run, write_fixture
from benchmarks.retrieval_holdout import package_digest

import statelore
from statelore.brief import brief_json_document, build_brief
from statelore.errors import MalformedRecordError, NotFoundError
from statelore.git_info import GitState
from statelore.model import Confidence, Handoff, HandoffStatus, KnowledgeRecord, RecordKind, RecordStatus, rendered_handoff_body
from statelore.paths import compute_checkout_id, validate_safe_slug
from statelore.safe_fs import safe_read_text
from statelore.store import MemoryStore, StoreSnapshot

PROJECT = "storage-experiment"
QUERY = "metadata reconciliation"
FIXTURE_HEAD = "a" * 40
OPERATIONS = ("fresh_resume", "snapshot_cold", "snapshot_warm", "missing_id", "resume", "search", "note", "handoff", "archive", "export")
Item = KnowledgeRecord | Handoff


class StrictProjection(MemoryStore):
    """In-process parse cache. Every lookup still opens and verifies canonical bytes."""

    def __init__(self, root: Path, project_id: str) -> None:
        super().__init__(root, project_id)
        self.parsed: dict[Path, Item] = {}
        self.hits = self.parses = self.bytes_hashed = 0

    def _item_registry(self, item_id: str | None = None) -> dict[str, list[Path]]:
        registry = super()._item_registry(item_id)
        if item_id is None and self.parsed:
            present = {path for paths in registry.values() for path in paths}
            self.parsed = {path: item for path, item in self.parsed.items() if path in present}
        return registry

    def _read_item(self, item_id: str, path: Path) -> Item:
        # Match the checked Markdown parser boundary on b94023a. The upstream
        # inventory, duplicate rules, lineage projection and journal still run.
        if not path.stem.isascii() or validate_safe_slug(path.stem, field_name="filename ID") != item_id:
            raise MalformedRecordError(f"Invalid Markdown filename {path.name!r}.")
        raw = safe_read_text(self.root, path, canonical_root=True)
        canonical_bytes = raw.encode("utf-8")  # The guarded binary reader decodes strict UTF-8 only.
        digest = hashlib.sha256(canonical_bytes).hexdigest()
        self.bytes_hashed += len(canonical_bytes)
        previous = self.parsed.get(path)
        if previous is not None and previous.file_digest == digest:
            self.hits += 1
            item = deepcopy(previous)
            item.file_path = path
            return item
        self.parsed.pop(path, None)
        item: Item
        if path.parent in (self.records_dir, self.archive_records_dir):
            item = KnowledgeRecord.from_markdown(raw)
            archived = item.status in {RecordStatus.ARCHIVED, RecordStatus.RETRACTED}
        else:
            item = Handoff.from_markdown(raw)
            archived = item.status == HandoffStatus.ARCHIVED
        if item.id != item_id:
            raise MalformedRecordError(f"Filename {path.name!r} does not match its frontmatter ID.")
        if path.parent in self._archive_dirs and not archived:
            raise MalformedRecordError(f"Archive file {path.name!r} has a non-archived status.")
        item.file_path, item.file_digest = path, digest
        self.parsed[path] = deepcopy(item)
        self.parses += 1
        return item


def open_store(variant: str, root: Path) -> Any:
    if variant == "A":
        return MemoryStore(root, PROJECT)
    if variant == "B":
        return StrictProjection(root, PROJECT)
    from benchmarks.canonical_sqlite import SqliteAuthority

    return SqliteAuthority(root, PROJECT)


def sample(callback: Callable[[], Any]) -> tuple[Any, dict[str, float]]:
    cpu, start = time.process_time_ns(), time.perf_counter_ns()
    result = callback()
    return result, {"wall_ms": (time.perf_counter_ns() - start) / 1e6, "python_cpu_ms": (time.process_time_ns() - cpu) / 1e6}


def module_digests(paths: list[Path]) -> dict[str, dict[str, str]]:
    result = {}
    for path in paths:
        content = path.read_bytes()
        result[path.name] = {
            "sha256": hashlib.sha256(content).hexdigest(),
            "git_blob": hashlib.sha1(f"blob {len(content)}\0".encode() + content, usedforsecurity=False).hexdigest(),
        }
    return result


def snapshot_key(snapshot: StoreSnapshot) -> str:
    data = [
        [item.to_dict() for item in sorted(items, key=lambda item: item.id)]
        for items in (snapshot.records, snapshot.archived_records, snapshot.handoffs, snapshot.archived_handoffs)
    ]
    encoded = json.dumps([data, [vars(error) for error in snapshot.errors]], sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def write_payload(item: Item) -> dict[str, Any]:
    """Normalize only wall-clock fields and the Markdown-generated handoff body."""
    payload = item.to_dict()
    del payload["created_at"], payload["updated_at"]
    if isinstance(item, Handoff):
        payload["body"] = rendered_handoff_body(item)
    return payload


def resume(store: Any, workspace: Path) -> str:
    git = GitState(available=True, is_repo=True, repo_root=workspace, branch="main", head_sha=FIXTURE_HEAD)
    result = build_brief(store, workspace, task="known-task", git_state=git)
    result.store_path = "synthetic-store"
    result.workspace_root = "synthetic-workspace"
    return json.dumps(brief_json_document(result), ensure_ascii=False, indent=2) + "\n"


def discover(store: Any) -> list[tuple[dict[str, Any], str]]:
    found = MemoryStore.search_records(store, query=QUERY, limit=5)
    return [(record.to_dict(), status) for record, status in found]


def assert_resume_scope(document: str, count: int) -> None:
    payload = json.loads(document)
    if not count:
        if payload["handoff_status"] != "none":
            raise AssertionError("Empty fixture unexpectedly recovered a task")
        return
    expected_records = {f"rec-fixture-{index:05d}" for index in range(min(count, 3))}
    handoff = payload.get("matched_handoff") or {}
    returned = {record["id"] for record in payload["active_records"]}
    if payload["handoff_status"] != "matched" or handoff.get("id") != "ho-fixture" or not expected_records <= returned:
        raise AssertionError("Fixture must serialize the matched task and every planted related record")


def missing_id(store: Any) -> None:
    try:
        store.get_item("rec-no-such-fixture-id")
    except NotFoundError:
        return
    raise AssertionError("Unexpected lookup result for an absent ID")


def fresh_resume(variant: str, store: Any, workspace: Path) -> tuple[str, dict[str, float]]:
    command = [sys.executable, "-B", "-m", "benchmarks.canonical_storage", "_fresh", variant, str(store.root), str(workspace)]
    output, timing = timed_run(command, env=dict(os.environ, PYTHONUTF8="1"), cwd=Path.cwd())
    return output, timing


def check_same_stamp_edit(store: StrictProjection) -> dict[str, int | bool]:
    path = store.records_dir / "rec-fixture-00000.md"
    previous = store.get_item(path.stem)
    original = path.read_bytes()
    metadata = path.stat()
    revised = original.replace(b"Metadata reconciliation", b"External reconciliation")
    if revised == original or len(revised) != len(original):
        raise AssertionError("The edit probe must change bytes without changing size")
    try:
        path.write_bytes(revised)
        os.utime(path, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
        current = path.stat()
        if (current.st_size, current.st_mtime_ns) != (metadata.st_size, metadata.st_mtime_ns):
            raise AssertionError("The filesystem did not reproduce the original size/mtime")
        parsed = store.get_item(path.stem)
        if not isinstance(parsed, KnowledgeRecord) or not parsed.title.startswith("External reconciliation"):
            raise AssertionError("Projection hid a same-size, same-mtime edit")
        if parsed.file_digest == previous.file_digest:
            raise AssertionError("Projection kept the previous digest")
    finally:
        path.write_bytes(original)
        os.utime(path, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
    if store.get_item(path.stem).to_dict() != previous.to_dict():
        raise AssertionError("Projection hid restoration of the original bytes")
    return {"same_size": True, "same_mtime": True, "edit_and_restoration_visible": True, "record_bytes": len(original)}


def mutation(store: Any, variant: str, operation: str, index: int, workspace: Path, archive_ids: list[str]) -> tuple[Item, dict[str, float]]:
    title = f"Synthetic storage write {index}"
    if operation == "note":
        item = KnowledgeRecord(
            id=f"rec-bench-{index}",
            kind=RecordKind.FACT,
            status=RecordStatus.ACTIVE,
            confidence=Confidence.OBSERVED,
            title=title,
            body="Record the verification result.",
            created_at=FIXED_TIME,
            updated_at=FIXED_TIME,
        )
        if variant != "C":
            _, elapsed = sample(lambda: store.add_record(kind=item.kind, title=item.title, body=item.body, record_id=item.id))
            return item, elapsed
    elif operation == "handoff":
        item = Handoff(
            id=f"ho-bench-{index}",
            task=f"batch-{index}",
            status=HandoffStatus.OPEN,
            summary=title,
            next_step="Resume the verification.",
            checkout_id=compute_checkout_id(workspace),
            created_at=FIXED_TIME,
            updated_at=FIXED_TIME,
        )
        if variant != "C":
            _, elapsed = sample(
                lambda: store.add_handoff(
                    task=item.task,
                    summary=item.summary,
                    next_step=item.next_step,
                    checkout_id=item.checkout_id,
                    handoff_id=item.id,
                )
            )
            return item, elapsed
    else:
        item_id = archive_ids[index % len(archive_ids)]
        item = replace(store.get_item(item_id), status=RecordStatus.ARCHIVED)
        if variant != "C":
            _, elapsed = sample(lambda: store.archive_item(item_id))
            return item, elapsed

    _, elapsed = sample(lambda: store.put(item, archive=operation == "archive"))
    return item, elapsed


def measure_scale(args: argparse.Namespace, base: Path, count: int, output: dict[str, Any], persist: Callable[[], None]) -> None:
    cell = base / str(count)
    workspace = cell / "workspace"
    workspace.mkdir(parents=True)
    source = MemoryStore(cell / "original", PROJECT)
    source.init()
    fixture = write_fixture(source.root, workspace, count, FIXTURE_HEAD, False)
    if count:
        path = source.handoffs_dir / "ho-fixture.md"
        fixture["fixture_handoff_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    row: dict[str, Any] = {"fixture": fixture, "initialization": {}, "operations": {}, "parity": {}}
    output["scales"][str(count)] = row
    stores: dict[str, Any] = {}
    writes = {"note", "handoff", "archive"}.intersection(args.operations)
    for variant in args.variants:
        if variant == "A":
            stores[variant] = source
            continue
        root = cell / variant
        if variant == "B":
            if writes:
                shutil.copytree(source.root, root)
            else:
                root = source.root
        store = stores[variant] = open_store(variant, root)
        if variant == "C":
            _, elapsed = sample(partial(store.import_from, source))
            row["initialization"]["C_explicit_import"] = {"raw": [elapsed], "summary": summarize([elapsed])}

    reference_snapshot = snapshot_key(source.load_snapshot(include_archived=True))
    reference_resume, reference_search = resume(source, workspace), discover(source)
    assert_resume_scope(reference_resume, count)
    for variant, store in stores.items():
        if variant != "A":
            if snapshot_key(store.load_snapshot(include_archived=True)) != reference_snapshot:
                raise AssertionError(f"{variant} snapshot differs at scale {count}")
            if resume(store, workspace) != reference_resume or discover(store) != reference_search:
                raise AssertionError(f"{variant} recovery or discovery differs at scale {count}")
        row["parity"][variant] = {"snapshot": True, "serialized_resume": True, "search_rank_and_payload": True}
    if count and "B" in stores:
        row["same_stamp_edit"] = check_same_stamp_edit(stores["B"])
    persist()

    archives = [f"rec-fixture-{index:05d}" for index in range(count) if index % 10 != 9]
    for operation in (name for name in OPERATIONS if name in args.operations):
        if operation == "archive" and not archives:
            continue
        operation_results = row["operations"][operation] = {label: {"raw": []} for label in stores}
        # Export has a verified round trip and one costly sample per strategy.
        repetitions = 1 if operation == "export" else args.repetitions
        for index in range(repetitions):
            ordered = list(stores) if index % 2 == 0 else list(reversed(stores))
            for label in ordered:
                store = stores[label]
                projected = (store.hits, store.parses, store.bytes_hashed) if label == "B" else None
                if operation == "fresh_resume":
                    result, timing = fresh_resume(label, store, workspace)
                    if result.replace("\r\n", "\n") != reference_resume:
                        raise AssertionError(f"{label} fresh worker recovered different context")
                elif operation in {"snapshot_cold", "snapshot_warm"}:
                    if operation == "snapshot_cold" and label == "B":
                        store.parsed.clear()
                    result, timing = sample(partial(store.load_snapshot, include_archived=True))
                    if snapshot_key(result) != reference_snapshot:
                        raise AssertionError(f"{label} snapshot changed during the timed comparison")
                elif operation == "resume":
                    result, timing = sample(partial(resume, store, workspace))
                    if result != reference_resume:
                        raise AssertionError(f"{label} recovered different context")
                elif operation == "search":
                    result, timing = sample(partial(discover, store))
                    if result != reference_search:
                        raise AssertionError(f"{label} returned different search results")
                elif operation == "missing_id":
                    _, timing = sample(partial(missing_id, store))
                elif operation == "export":
                    expected = snapshot_key(store.load_snapshot(include_archived=True))
                    target = cell / f"export-{label}"
                    export = store.export_markdown if label == "C" else partial(store.export_bundle, fmt="markdown-dir")
                    _, timing = sample(partial(export, target))
                    if snapshot_key(MemoryStore(target, PROJECT).load_snapshot(include_archived=True)) != expected:
                        raise AssertionError(f"{label} exported a different Markdown snapshot")
                else:
                    item, timing = mutation(store, label, operation, index, workspace, archives)
                    saved = store.get_item(item.id)
                    if write_payload(saved) != write_payload(item):
                        raise AssertionError(f"{label} did not preserve the synthetic {operation} write")
                if projected is not None and operation not in {"fresh_resume", "export", "note", "handoff", "archive"}:
                    timing.update(
                        dict(
                            zip(
                                ("projection_hits", "projection_parses", "projection_bytes_hashed"),
                                (store.hits - projected[0], store.parses - projected[1], store.bytes_hashed - projected[2]),
                                strict=True,
                            )
                        )
                    )
                data = operation_results[label]
                data["raw"].append(timing)
                data["summary"] = summarize(data["raw"])
            if index == 0 or index + 1 == repetitions:
                persist()
        for label, data in operation_results.items():
            summary = data["summary"]
            print(f"{count:6} {label} {operation:15} n={summary['n']:2} {summary['p50_ms']:.2f}/{summary['p95_ms']:.2f} ms", flush=True)
    row["store_bytes_after_operations"] = {label: directory_size(store.root) for label, store in stores.items()}
    persist()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, required=True, help="Exact source archive src directory, also on PYTHONPATH")
    parser.add_argument("--commit", required=True, help="Full Git SHA of the source archive")
    parser.add_argument("--variants", nargs="+", choices=("A", "B", "C"), default=("A", "B", "C"))
    parser.add_argument("--scales", nargs="+", type=int, default=(0, 100, 1000, 10000))
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--operations", nargs="+", choices=OPERATIONS, default=OPERATIONS)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.repetitions < 1 or min(args.scales) < 0:
        parser.error("Require positive repetitions and nonnegative scales")
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        parser.error("Require a full lowercase Git SHA")
    if Path(statelore.__file__).resolve().parent.parent != args.src.resolve():
        parser.error("PYTHONPATH must select the exact source archive named by --src")
    args.variants = tuple(dict.fromkeys(args.variants))
    result = {
        "baseline_commit": args.commit,
        "source_package_sha256": package_digest(args.src),
        "fixture_seed": SEED,
        "os": platform.platform(),
        "cpu": platform.processor(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "conditions": {
            "pair_order": "alternates the strategy order per repetition within each operation",
            "fresh_resume": "separate interpreter and empty projection with OS cache already warmed",
            "snapshot_cold": "clear the B parse cache before timing, OS caches remain warm",
            "snapshot_warm": "OS caches and the B parse cache remain warm",
            "resume": "actual build_brief and JSON serializer with a matching synthetic Git identity, excluding Git process time",
            "search": "actual MemoryStore search method with shared ranking and variant snapshot source",
            "missing_id": "storage-level no-op lookup for an absent ID",
            "writes": "same unique explicit IDs and content, Markdown uses normal validation with explicit ID; C times prevalidated transactional put",
            "archive": "same archive target IDs; C prepares model outside timing and uses transactional put",
            "export": "one measured complete portable export per variant, round-trip verification outside timing",
            "fixture": "setup, copying, semantic validation and writes after measurement are outside operations",
            "read_only_markdown": "A and B use identical canonical files when neither variant writes records",
            "filesystem_cache": "OS cache state uncontrolled, no eviction",
        },
        "scales": {},
    }
    here = Path(__file__).resolve().parent
    scripts = [here / name for name in ("canonical_storage.py", "rc_performance.py", "retrieval_holdout.py")]
    if "C" in args.variants:
        from benchmarks import canonical_sqlite

        scripts.append(Path(canonical_sqlite.__file__).resolve())
        result["sqlite_features"] = canonical_sqlite.sqlite_features()
    digests = result["benchmark_sources"] = module_digests(scripts)

    def persist() -> None:
        if module_digests(scripts) != digests:
            raise RuntimeError("Benchmark source files changed during the run")
        save_report(args.out, result)

    with tempfile.TemporaryDirectory(prefix="statelore-canonical-experiment-") as temporary:
        for count in dict.fromkeys(args.scales):
            measure_scale(args, Path(temporary), count, result, persist)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "_fresh":
        print(resume(open_store(sys.argv[2], Path(sys.argv[3])), Path(sys.argv[4])), end="")
    else:
        main()
