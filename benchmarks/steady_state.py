"""Time ordinary operations on an already populated store.

Fixture files are written directly. That cost is reported separately and is not
the cost of brief, search, note, or handoff.

    python benchmarks/steady_state.py
"""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

from statelore.brief import build_brief, format_brief_text
from statelore.git_info import GitState
from statelore.model import Confidence, KnowledgeRecord, RecordKind, RecordStatus
from statelore.store import MemoryStore


def _write_fixture(store: MemoryStore, count: int) -> float:
    started = time.perf_counter()
    store.init()
    for index in range(count):
        record = KnowledgeRecord(
            id=f"rec-fix-{index:04d}",
            kind=RecordKind.FACT,
            status=RecordStatus.ACTIVE,
            confidence=Confidence.OBSERVED,
            title=f"Distractor {index}",
            body="unrelated observation " * 20,
            topic=f"misc{index % 17}",
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
        )
        target = store.records_dir / f"{record.id}.md"
        target.write_text(record.to_markdown(), encoding="utf-8")
    planted = KnowledgeRecord(
        id="rec-planted-decision",
        kind=RecordKind.DECISION,
        status=RecordStatus.ACTIVE,
        confidence=Confidence.OBSERVED,
        title="Keep storage in files",
        body="Use one user store.",
        topic="storage",
        created_at="2026-01-01T00:00:01Z",
        updated_at="2026-01-01T00:00:01Z",
    )
    (store.records_dir / f"{planted.id}.md").write_text(planted.to_markdown(), encoding="utf-8")
    return time.perf_counter() - started


def _time(label: str, func) -> tuple[str, float]:
    started = time.perf_counter()
    func()
    return label, time.perf_counter() - started


def measure(count: int, root: Path) -> list[tuple[str, float]]:
    store = MemoryStore(root / f"store-{count}", "demo-project")
    construction = _write_fixture(store, count)
    quiet = GitState(available=True, is_repo=False)
    rows = [("fixture write", construction)]
    rows.append(_time("brief", lambda: format_brief_text(build_brief(store, root, git_state=quiet))))
    rows.append(_time("search", lambda: store.search_records(query="storage files", limit=5)))
    rows.append(
        _time(
            "note",
            lambda: store.add_record(
                kind=RecordKind.DECISION,
                title=f"Steady note {count}",
                body="Saved after the fixture existed.",
                topic="storage",
                confidence=Confidence.OBSERVED,
            ),
        )
    )
    rows.append(
        _time(
            "handoff",
            lambda: store.add_handoff(
                task="storage",
                summary="Steady handoff.",
                next_step="Continue from the saved note.",
                checkout_id="chk-steady",
            ),
        )
    )
    return rows


def main() -> None:
    os.environ["STATELORE_HOME"] = tempfile.mkdtemp(prefix="statelore-steady-")
    root = Path(os.environ["STATELORE_HOME"])
    print("records | operation | seconds")
    for count in (200, 1000):
        for label, seconds in measure(count, root):
            print(f"{count} | {label} | {seconds:.4f}")


if __name__ == "__main__":
    main()
