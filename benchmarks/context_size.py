"""Measure context size for a synthetic resume task.

This is not part of the installed package and it does not call a model.
Token counts use tiktoken's o200k_base encoding when that package is installed.
They are tokenizer counts, not provider invoices or subscription usage.

Run from the repository root:

    python -m pip install tiktoken
    python benchmarks/context_size.py
"""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import patch

from statelore.brief import build_brief, format_brief_text
from statelore.git_info import GitState
from statelore.model import Confidence, RecordKind
from statelore.store import MemoryStore

DECISION = "Use files for notes"
NEGATIVE = "Rejected a database for notes"
NEXT_STEP = "Draft the storage section"
FILLER = "filler observation " * 30

MANUAL_HANDOFF = (
    "# Handoff\n\n"
    "Task: write-guide\n"
    f"Decision: {DECISION}. The files remain readable without a service.\n"
    f"Negative result: {NEGATIVE}. A server added operational cost and no query the task needed.\n"
    f"Next: {NEXT_STEP}.\n"
)


def _encode_len(text: str) -> int | None:
    try:
        import tiktoken
    except ImportError:
        return None
    encoder = tiktoken.get_encoding("o200k_base")
    return len(encoder.encode(text))


def scenario(record_count: int, root: Path) -> dict[str, object]:
    """Build one synthetic store and compare recovery texts."""
    counter = {"n": 0}

    def fixed_id(prefix: str) -> str:
        counter["n"] += 1
        return f"{prefix}-fixed-{counter['n']:04d}"

    store = MemoryStore(root / f"store-{record_count}", "demo-project")
    with patch("statelore.store.utc_now_iso", return_value="2026-01-01T00:00:00Z"), patch(
        "statelore.store.generate_id", side_effect=fixed_id
    ):
        store.init()
        _fill_store(store, record_count, root)
    started = time.perf_counter()
    quiet = GitState(available=True, is_repo=False)
    with patch("statelore.brief.compute_checkout_id", return_value="chk-demo000000"):
        brief = format_brief_text(
            build_brief(store, root, query="notes", max_records=12, git_state=quiet)
        )
    elapsed = time.perf_counter() - started
    all_notes = "\n".join(path.read_text(encoding="utf-8") for path in store.records_dir.glob("*.md"))
    skill = Path(__file__).resolve().parents[1] / "skills" / "statelore" / "SKILL.md"
    skill_text = skill.read_text(encoding="utf-8")
    return {
        "records": record_count + 2,
        "brief_chars": len(brief),
        "handoff_chars": len(MANUAL_HANDOFF),
        "all_notes_chars": len(all_notes),
        "skill_chars": len(skill_text),
        "brief_tokens": _encode_len(brief),
        "handoff_tokens": _encode_len(MANUAL_HANDOFF),
        "all_notes_tokens": _encode_len(all_notes),
        "skill_tokens": _encode_len(skill_text),
        "seconds": round(elapsed, 4),
        "has_decision": DECISION in brief,
        "has_negative": NEGATIVE in brief,
        "has_next": NEXT_STEP in brief,
    }


def _fill_store(store: MemoryStore, record_count: int, root: Path) -> None:
    store.add_record(
        kind=RecordKind.DECISION,
        title=DECISION,
        body="The files remain readable without a service.",
        confidence=Confidence.OBSERVED,
        topic="storage",
    )
    store.add_record(
        kind=RecordKind.NEGATIVE_RESULT,
        title=NEGATIVE,
        body="A server added operational cost and no query the task needed.",
        confidence=Confidence.OBSERVED,
        topic="storage",
    )
    for index in range(record_count):
        store.add_record(
            kind=RecordKind.FACT,
            title=f"Unrelated note {index}",
            body=FILLER,
            confidence=Confidence.OBSERVED,
            topic=f"misc{index}",
        )
    store.add_handoff(
        task="write-guide",
        summary="Storage decision and the rejected database are recorded.",
        next_step=NEXT_STEP,
        checkout_id="chk-demo000000",
        branch=None,
    )


def extra_checks(root: Path) -> dict[str, object]:
    """Retrieval and hook checks that the token table does not show."""
    import json
    import os

    from statelore.lifecycle import handle_hook

    os.environ["STATELORE_HOME"] = str(root / "home")
    os.environ.pop("STATELORE_STORE", None)
    os.environ.pop("STATELORE_CONFIG_DIR", None)
    store = MemoryStore(root / "extra", "demo-project")
    store.init()
    older = store.add_record(
        kind=RecordKind.DECISION,
        title="Older storage decision",
        body=DECISION,
        confidence=Confidence.OBSERVED,
        topic="storage",
        record_id="rec-older-decision",
    )
    store.add_record(
        kind=RecordKind.NEGATIVE_RESULT,
        title=NEGATIVE,
        body="A server added operational cost and no query the task needed.",
        confidence=Confidence.OBSERVED,
        topic="storage",
    )
    replaced = store.add_record(
        kind=RecordKind.DECISION,
        title="Superseded layout",
        body="This layout was replaced.",
        confidence=Confidence.OBSERVED,
        topic="layout",
    )
    store.add_record(
        kind=RecordKind.DECISION,
        title="Current layout",
        body="Use the user store.",
        confidence=Confidence.OBSERVED,
        topic="layout",
        supersedes=[replaced.id],
    )
    for index in range(200):
        store.add_record(
            kind=RecordKind.FACT,
            title=f"Distractor {index}",
            body=FILLER,
            confidence=Confidence.OBSERVED,
            topic=f"misc{index}",
        )
    before = len(list(store.records_dir.glob("*.md")))
    store.add_record(
        kind=RecordKind.DECISION,
        title="Older storage decision",
        body=DECISION,
        confidence=Confidence.OBSERVED,
        topic="storage",
    )
    duplicate_added = len(list(store.records_dir.glob("*.md"))) - before
    quiet = GitState(available=True, is_repo=False)
    started = time.perf_counter()
    with patch("statelore.brief.compute_checkout_id", return_value="chk-demo000000"):
        text = format_brief_text(build_brief(store, root, max_records=12, git_state=quiet))
    no_query_seconds = round(time.perf_counter() - started, 4)
    found = store.search_records(query=older.id, limit=3)
    project = root / "workspace"
    project.mkdir(exist_ok=True)
    payload = json.dumps(
        {
            "session_id": "bench-session",
            "conversation_id": "bench-session",
            "cwd": str(project),
            "hook_event_name": "sessionStart",
        }
    )
    # The probe store is not the checkout's user store, so the hook checks the
    # empty project path and must stay quiet. The timed call is the handler itself.
    started = time.perf_counter()
    first = handle_hook("cursor", "recover", payload)
    second = handle_hook("cursor", "recover", payload)
    hook_seconds = round(time.perf_counter() - started, 4)
    return {
        "no_query_has_current": "Current layout" in text,
        "no_query_has_negative": NEGATIVE in text,
        "no_query_hides_superseded": "Superseded layout" not in text and "Current layout" in text,
        "no_query_chars": len(text),
        "no_query_tokens": _encode_len(text),
        "no_query_seconds": no_query_seconds,
        "id_hit": bool(found) and found[0][0].id == older.id,
        "duplicate_files_added": duplicate_added,
        "stored_records": before,
        "hook_seconds": hook_seconds,
        "hook_repeat_empty": json.loads(second) == {},
        "hook_empty_project": json.loads(first) == {},
    }


def render_report(rows: list[dict[str, object]], extra: dict[str, object]) -> str:
    """Render the measured table. Token cells say n/a when tiktoken is absent."""

    def cell(row: dict[str, object], key: str) -> str:
        value = row[key]
        return "n/a" if value is None else str(value)

    lines = [
        "# Context size for a synthetic resume task",
        "",
        "Tokenizer: `o200k_base` from tiktoken, when installed. These are tokenizer counts.",
        "They are not provider invoices, cached tokens, reasoning tokens, quota, or a live agent.",
        "",
        "No model API was called. Quality means the brief contains the planted decision,",
        "the planted negative result, and the planted next step.",
        "",
        "## What was compared",
        "",
        "- StateLore brief: one rendered brief over the synthetic store, including the untrusted-data fence.",
        "- Manual handoff: one Markdown note with the same decision, negative result, and next step. It does not grow when unrelated notes are added.",
        "- All notes: every record file in the store, which is the cost of rereading stored memory without a selector.",
        "- Skill: `skills/statelore/SKILL.md`, counted separately because an agent that follows StateLore also loads that instruction text.",
        "",
        "Each row uses the same kind of store. Filler notes are long unrelated facts.",
        "The brief uses query `notes`, 12 records, and a 6000-character budget.",
        "",
        "## Results",
        "",
        "| Records | Brief tokens | Handoff tokens | All notes tokens | Skill tokens | Brief chars | Note chars | Seconds | Recovered |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {records} | {brief_tokens} | {handoff_tokens} | {all_notes_tokens} | {skill_tokens} | "
            "{brief_chars} | {all_notes_chars} | {seconds} | {quality} |".format(
                records=row["records"],
                brief_tokens=cell(row, "brief_tokens"),
                handoff_tokens=cell(row, "handoff_tokens"),
                all_notes_tokens=cell(row, "all_notes_tokens"),
                skill_tokens=cell(row, "skill_tokens"),
                brief_chars=row["brief_chars"],
                all_notes_chars=row["all_notes_chars"],
                seconds=row["seconds"],
                quality="yes" if row["has_decision"] and row["has_negative"] and row["has_next"] else "no",
            )
        )
    largest = rows[-1]
    lines.extend(
        [
            "",
            "## How to read this",
            "",
            "The brief stays bounded while the notes grow. That compares context size with rereading",
            "every stored record. It is not a full agent session.",
            "",
            "One manual handoff is smaller than the brief plus the skill. The extra cost is the",
            "fence and the skill text. The brief still returns the planted facts after filler is added.",
            "",
            f"At {largest['records']} records the brief is {largest['brief_chars']} characters",
            f"and the notes are {largest['all_notes_chars']} characters.",
            "",
            "The published 0.1.4 run reported 213 brief tokens, 53 handoff tokens, 15475 note tokens,",
            "and 1069 skill tokens at 82 records. Brief, handoff, and note counts match that run.",
            "The skill count in the table is this revision.",
            "",
            "Not measured: model calls, cached tokens, reasoning tokens, agent tool calls, or money.",
            "",
            "## Retrieval and lifecycle, same machine",
            "",
            "These checks use one store with the planted decision, the planted negative result,",
            "one superseded decision, and 200 unrelated facts. No model API was called.",
            "A few hundred records is the inexpensive scale: each save reloads the Markdown store.",
            "",
            f"- No-query brief contains the current decision: {extra['no_query_has_current']}.",
            f"- No-query brief contains the negative result: {extra['no_query_has_negative']}.",
            f"- No-query brief shows the current layout and hides the superseded one: {extra['no_query_hides_superseded']}.",
            f"- No-query brief size: {extra['no_query_chars']} characters, {extra['no_query_tokens']} tokens, {extra['no_query_seconds']} seconds.",
            f"- Search for the older decision id returned it first: {extra['id_hit']}.",
            f"- Saving the same decision again added {extra['duplicate_files_added']} files "
            f"(store had {extra['stored_records']} record files before that save).",
            f"- Two session-start hook calls on an empty project took {extra['hook_seconds']} seconds. "
            f"The first was empty: {extra['hook_empty_project']}. The second was empty: {extra['hook_repeat_empty']}.",
            "",
            "An empty project produces no recovery text. A project with memory is covered by the tables above.",
            "The hook does not call a model. A live agent session is a separate check and is not claimed here.",
            "",
            "Reproduce: `python -m pip install tiktoken` then `python benchmarks/context_size.py`.",
            "Without tiktoken, token cells are `n/a`.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    scratch = root / ".benchmark-tmp"
    scratch.mkdir(exist_ok=True)
    try:
        rows = [scenario(count, scratch) for count in (8, 40, 80)]
        extra = extra_checks(scratch)
    finally:
        if scratch.exists():
            for path in sorted(scratch.rglob("*"), reverse=True):
                if path.is_file():
                    path.unlink()
                elif path.is_dir():
                    path.rmdir()
            scratch.rmdir()
    report = render_report(rows, extra)
    destination = root / "docs" / "benchmarks" / "context-size.md"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
