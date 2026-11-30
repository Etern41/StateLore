"""Bound the benefit of a task view after canonical data is already verified."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from typing import cast

from benchmarks.canonical_storage import snapshot_key
from benchmarks.rc_performance import summarize

from statelore import brief as compiler
from statelore.brief import brief_json_document, build_brief
from statelore.git_info import GitState
from statelore.model import Confidence, Handoff, HandoffStatus, KnowledgeRecord, RecordKind, RecordStatus
from statelore.paths import compute_checkout_id
from statelore.store import MemoryStore, StoreSnapshot

STAMP = "2026-01-01T00:00:00Z"


def record(number: int, *, conflicts: list[str] | None = None) -> KnowledgeRecord:
    return KnowledgeRecord(
        id=f"rec-fixture-{number}", title=f"Fixture result {number}", topic=f"fixture-topic-{number}",
        body="Synthetic verification evidence for the local IO workload. " * 3,
        kind=RecordKind.NEGATIVE_RESULT if conflicts else RecordKind.FACT,
        status=RecordStatus.ACTIVE, confidence=Confidence.OBSERVED, conflicts_with=conflicts or [],
        created_at=STAMP, updated_at=STAMP,
    )


def full_brief(snapshot: StoreSnapshot, workspace: Path) -> str:
    source = SimpleNamespace(root=workspace, project_id="fixture", load_snapshot=lambda **_options: snapshot)
    result = build_brief(cast(MemoryStore, source), workspace, task="known-task", git_state=GitState(available=True, is_repo=False))
    result.store_path = "fixture/store"
    result.workspace_root = "fixture/workspace"
    return json.dumps(brief_json_document(result), ensure_ascii=False, indent=2) + "\n"


def observe(operation: Callable[[], str], expected: str, repetitions: int) -> dict:
    timings = []
    for _ in range(repetitions):
        start = perf_counter()
        actual = operation()
        timings.append({"wall_ms": (perf_counter() - start) * 1000})
        if actual != expected:
            raise RuntimeError("The candidate view changed the serialized brief")
    return {"summary": summarize(timings), "raw": timings}


def experiment(workspace: Path, count: int, repetitions: int) -> dict:
    rows = [record(number) for number in range(count)]
    handoff = Handoff(
        id="ho-fixture", task="known-task", status=HandoffStatus.OPEN, checkout_id=compute_checkout_id(workspace),
        summary="Recorded the fixture plan", next_step="Check the linked conditions", related_records=[rows[0].id],
        created_at=STAMP, updated_at=STAMP,
    )
    before = StoreSnapshot(records=rows, handoffs=[handoff])
    new_conflict = record(count, conflicts=[rows[0].id])
    after = StoreSnapshot(records=[*rows, new_conflict], handoffs=[handoff])
    exact = full_brief(after, workspace)
    direct_ids = full_brief(StoreSnapshot(records=rows[:1], handoffs=[handoff]), workspace)
    stale_view = full_brief(before, workspace)
    exact_key = snapshot_key(after)
    if new_conflict.id not in exact or new_conflict.id in direct_ids or new_conflict.id in stale_view or snapshot_key(before) == exact_key:
        raise RuntimeError("The negative dependency is missing from the fixture or its oracle")

    def verified_view() -> str:
        return exact if snapshot_key(after) == exact_key else full_brief(after, workspace)

    return {
        "count_before_conflict": count,
        "uncached_compile": observe(lambda: full_brief(after, workspace), exact, repetitions),
        "view_hit_after_checking_complete_snapshot": observe(verified_view, exact, repetitions),
        "blindly_retained_view_misses_new_conflict": stale_view != exact,
        "positive_id_lookup_misses_new_conflict": direct_ids != exact,
        "digest_changes_when_unseen_conflict_is_added": snapshot_key(before) != exact_key,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scales", nargs="+", type=int, default=(1000, 10000))
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if min(args.scales) < 1 or args.repetitions < 1:
        parser.error("Require at least one record and one observation")
    data = [experiment(Path.cwd(), size, args.repetitions) for size in args.scales]
    report = {
        "compiler_sha256": hashlib.sha256(Path(compiler.__file__).read_bytes()).hexdigest(),
        "scope": "Pure compile and validated in-process memo after loading the full snapshot. Disk and CLI startup excluded.",
        "scales": data,
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for row in data:
        print(row["count_before_conflict"], row["uncached_compile"]["summary"]["p50_ms"], row["view_hit_after_checking_complete_snapshot"]["summary"]["p50_ms"])


if __name__ == "__main__":
    main()
