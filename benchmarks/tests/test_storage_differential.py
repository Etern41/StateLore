"""Use corrected Markdown as the oracle for the isolated canonical SQLite experiment."""

from __future__ import annotations

import random
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from benchmarks.canonical_sqlite import SqliteAuthority

from statelore.brief import brief_json_document, build_brief, format_brief_text
from statelore.git_info import GitState
from statelore.model import KnowledgeRecord, RecordKind, RecordStatus
from statelore.paths import compute_checkout_id
from statelore.store import MemoryStore, StoreSnapshot


def _contents(snapshot: StoreSnapshot) -> dict:
    assert not snapshot.errors
    return {
        field: {item.id: item.to_dict() for item in getattr(snapshot, field)}
        for field in ("records", "archived_records", "handoffs", "archived_handoffs")
    }


@pytest.mark.parametrize("seed", [293, 530, 795])
def test_isolated_canonical_authority_matches_a_mutation_trace(tmp_path: Path, seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311 - fixed synthetic trace
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    checkout = compute_checkout_id(workspace)
    markdown = MemoryStore(tmp_path / "markdown", "fixture")
    markdown.init()
    candidate = SqliteAuthority(tmp_path / "sqlite", "fixture")
    candidate.import_from(markdown)

    for step in range(35):
        snapshot = markdown.load_snapshot(include_archived=True)
        active = [record for record in snapshot.records if record.status == RecordStatus.ACTIVE]
        branch = rng.choice(("main", "side"))
        operation = rng.randrange(5)
        if operation in (0, 1) or not active:
            old = rng.choice(active) if active else None
            row = markdown.add_record(
                kind=rng.choice((RecordKind.FACT, RecordKind.DECISION, RecordKind.NEGATIVE_RESULT)),
                record_id=f"rec-fixture-{step}", title=f"Fixture decision {step}", body=f"Result for step {step}",
                topic=rng.choice(("release", "verification")), evidence=[f"Synthetic evidence {step}"],
                supersedes=[old.id] if old and operation == 1 else None,
                conflicts_with=[old.id] if old and operation == 0 else None,
            )
            candidate.put(row)
        elif operation == 2:
            link = rng.choice(active).id
            checkpoint = markdown.add_handoff(
                task="release", summary=f"Prepared fixture {step}", next_step="Check the evidence", branch=branch,
                checkout_id=checkout, related_records=[link], open_work=[f"Pending step {step}"],
            )
            candidate.put(checkpoint)
        elif operation == 3:
            record = rng.choice(active)
            before = candidate.get_item(record.id)
            markdown.archive_item(record.id, retract=bool(step % 2))
            archived = markdown.get_item(record.id)
            assert isinstance(archived, KnowledgeRecord)
            candidate.put(replace(archived, file_digest=before.file_digest), archive=True)
        else:
            record = rng.choice(active)
            assert record.file_path is not None
            item_path = record.file_path.relative_to(markdown.root)
            updated = replace(record, evidence=[*record.evidence, "Owner-checked fixture edit"])
            exported = candidate.export_markdown(tmp_path / f"exchange-{step}")
            (exported / item_path).write_text(updated.to_markdown(), encoding="utf-8", newline="")
            record.file_path.write_text(updated.to_markdown(), encoding="utf-8", newline="")
            candidate.import_from(MemoryStore(exported, "fixture"))

        assert _contents(candidate.load_snapshot(include_archived=True)) == _contents(markdown.load_snapshot(include_archived=True))
        git = GitState(available=True, is_repo=True, repo_root=workspace, branch=branch)
        reference = build_brief(markdown, workspace, task="release", git_state=git, max_chars=900)
        alternate = build_brief(cast(MemoryStore, candidate), workspace, task="release", git_state=git, max_chars=900)
        assert format_brief_text(reference) == format_brief_text(alternate)
        assert brief_json_document(reference) == brief_json_document(alternate)
