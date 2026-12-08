"""Transitive supersedes resolution, cycle detection, and structural conflict analysis."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass, field

from statelore.model import (
    CONFIDENCE_RANK,
    Confidence,
    KnowledgeRecord,
    RecordKind,
    RecordStatus,
    chronological_rank,
)


@dataclass(frozen=True)
class ConflictNotice:
    """A structural conflict or epistemic warning between knowledge records."""

    kind: str  # competing_topic | competing_replacements | explicit_conflict | unverified_override | cycle_member
    record_ids: tuple[str, ...]
    topic: str | None
    detail: str


@dataclass
class KnowledgeGraphReport:
    """Resolved effective state of a set of knowledge records."""

    active_records: list[KnowledgeRecord] = field(default_factory=list)
    # Legacy projection for readers of retirement status; never use as a unique answer
    # when the same predecessor also appears in competing_replacements.
    superseded_by: dict[str, str] = field(default_factory=dict)
    competing_replacements: dict[str, tuple[str, ...]] = field(default_factory=dict)
    cycles: list[list[str]] = field(default_factory=list)
    dangling_supersedes: list[tuple[str, str]] = field(default_factory=list)  # (record_id, missing_target_id)
    conflicts: list[ConflictNotice] = field(default_factory=list)


def records_for_branch(records: Iterable[KnowledgeRecord], branch: str | None) -> list[KnowledgeRecord]:
    """Return the project context plus records explicitly scoped to the current branch."""
    return [record for record in records if record.scope != "branch" or (branch is not None and record.branch == branch)]


def analyze_records(records: list[KnowledgeRecord]) -> KnowledgeGraphReport:
    """Resolve transitive supersedes, detect cycles, dangling refs, and structural conflicts.

    Epistemic invariant:
    - A newer record does NOT automatically supersede an older record on the same
      topic. Without an explicit ``supersedes`` link, two active records on the
      same topic are reported as a structural conflict (``competing_topic``).
    - If a lower-confidence record (e.g., ``tentative``) attempts to supersede a
      ``verified`` record, it is flagged as ``unverified_override`` and the older
      verified record is NOT silently hidden from conflict awareness.
    """
    report = KnowledgeGraphReport()
    by_id: dict[str, KnowledgeRecord] = {rec.id: rec for rec in records}

    forward: dict[str, list[str]] = {}

    for rec in sorted(records, key=lambda r: r.id):
        targets: list[str] = []
        for target_id in rec.supersedes:
            if target_id not in by_id:
                report.dangling_supersedes.append((rec.id, target_id))
                continue
            targets.append(target_id)
        forward[rec.id] = targets

    # Use a stack of iterators so a long on-disk history cannot exhaust Python's call stack.
    visited: set[str] = set()
    cycle_nodes: set[str] = set()
    seen_cycle_keys: set[tuple[str, ...]] = set()
    for rec_id in sorted(by_id):
        if rec_id in visited:
            continue
        visited.add(rec_id)
        path = [rec_id]
        positions = {rec_id: 0}
        stack = [iter(forward[rec_id])]
        while stack:
            nxt = next(stack[-1], None)
            if nxt is None:
                stack.pop()
                del positions[path.pop()]
            elif nxt in positions:
                cyc = [*path[positions[nxt]:], nxt]
                norm_key = tuple(sorted(set(cyc)))
                if norm_key not in seen_cycle_keys:
                    seen_cycle_keys.add(norm_key)
                    report.cycles.append(cyc)
                cycle_nodes.update(cyc)
            elif nxt not in visited:
                visited.add(nxt)
                positions[nxt] = len(path)
                path.append(nxt)
                stack.append(iter(forward[nxt]))

    if cycle_nodes:
        for cyc in report.cycles:
            report.conflicts.append(
                ConflictNotice(
                    kind="cycle_member",
                    record_ids=tuple(cyc),
                    topic=None,
                    detail=f"Circular supersedes chain detected: {' -> '.join(cyc)}",
                )
            )

    # Check for lower-confidence override attempts (e.g., tentative superseding verified)
    blocked_edges: set[tuple[str, str]] = set()  # (superseder_id, target_id)
    for rec in sorted(records, key=lambda r: r.id):
        for target_id in forward.get(rec.id, ()):
            target = by_id[target_id]
            if (
                target.confidence == Confidence.VERIFIED
                and CONFIDENCE_RANK[rec.confidence] < CONFIDENCE_RANK[target.confidence]
            ):
                blocked_edges.add((rec.id, target_id))
                if rec.status not in {RecordStatus.ACTIVE, RecordStatus.DISPUTED}:
                    continue
                report.conflicts.append(
                    ConflictNotice(
                        kind="unverified_override",
                        record_ids=(target_id, rec.id),
                        topic=rec.topic or target.topic,
                        detail=(
                            f"Record {rec.id} ({rec.confidence.value}) claims to supersede "
                            f"verified record {target_id} without matching verification strength."
                        ),
                    )
                )

    # Propagate terminal active successors through the valid acyclic edges. One
    # path can inherit a set without copying; only independent paths need a union.
    incoming = dict.fromkeys(by_id, 0)
    valid_forward: dict[str, list[str]] = {}
    for item_id, targets in forward.items():
        valid = [
            older_id for older_id in targets
            if item_id not in cycle_nodes and older_id not in cycle_nodes and (item_id, older_id) not in blocked_edges
        ]
        valid_forward[item_id] = valid
        for older_id in valid:
            incoming[older_id] += 1
    pending = deque(item_id for item_id, count in incoming.items() if not count)
    reached: dict[str, frozenset[str]] = {}
    root_groups: dict[frozenset[str], tuple[str, tuple[str, ...]]] = {}
    while pending:
        item_id = pending.popleft()
        roots = reached.pop(item_id, frozenset())
        if len(roots) == 1:
            report.superseded_by[item_id] = next(iter(roots))
        elif roots:
            if roots not in root_groups:
                newest = max(roots, key=lambda root_id: (chronological_rank(by_id[root_id].updated_at), root_id))
                root_groups[roots] = (newest, tuple(sorted(roots)))
            newest, root_ids = root_groups[roots]
            report.superseded_by[item_id] = newest
            report.competing_replacements[item_id] = root_ids
        elif by_id[item_id].status == RecordStatus.ACTIVE and item_id not in cycle_nodes:
            roots = frozenset((item_id,))
        for older_id in valid_forward[item_id]:
            if roots:
                previous = reached.get(older_id)
                reached[older_id] = previous | roots if previous is not None and previous != roots else roots
            incoming[older_id] -= 1
            if not incoming[older_id]:
                pending.append(older_id)

    for root_ids in sorted(ids for _, ids in root_groups.values()):
        report.conflicts.append(
            ConflictNotice(
                kind="competing_replacements",
                record_ids=root_ids,
                topic=None,
                detail="Multiple applicable terminal records replace the same predecessor. Review them before continuing.",
            )
        )

    # Active records are those explicitly ACTIVE and not transitively superseded
    for rec in records:
        if rec.status == RecordStatus.ACTIVE and rec.id not in report.superseded_by:
            report.active_records.append(rec)

    # Structural conflict detection among active records:
    # 1. Competing active records sharing the same non-empty topic and overlapping scope
    #    (excluding historical/error/negative_result annotations that can naturally coexist,
    #    while checking facts, decisions, and hypotheses against facts/decisions).
    by_topic_scope: dict[tuple[str, str], list[KnowledgeRecord]] = defaultdict(list)
    for rec in report.active_records:
        if rec.topic and rec.kind in {
            RecordKind.FACT,
            RecordKind.DECISION,
            RecordKind.HYPOTHESIS,
        }:
            by_topic_scope[(rec.topic, rec.scope)].append(rec)

    for (topic, scope), group in sorted(by_topic_scope.items()):
        if len(group) > 1:
            ids = tuple(sorted(r.id for r in group))
            kinds = ", ".join(f"{r.id}({r.kind.value}/{r.confidence.value})" for r in sorted(group, key=lambda x: x.id))
            report.conflicts.append(
                ConflictNotice(
                    kind="competing_topic",
                    record_ids=ids,
                    topic=topic,
                    detail=(
                        f"Multiple active records share topic '{topic}' (scope={scope}) without "
                        f"an explicit supersedes relationship: {kinds}. Recency does not auto-resolve."
                    ),
                )
            )

    # 2. Explicit conflicts_with between active records
    seen_explicit: set[tuple[str, str]] = set()
    active_ids = {r.id for r in report.active_records}
    for rec in sorted(report.active_records, key=lambda r: r.id):
        for other_id in rec.conflicts_with:
            if other_id in active_ids and other_id != rec.id:
                pair = (min(rec.id, other_id), max(rec.id, other_id))
                if pair not in seen_explicit:
                    seen_explicit.add(pair)
                    report.conflicts.append(
                        ConflictNotice(
                            kind="explicit_conflict",
                            record_ids=pair,
                            topic=rec.topic or by_id[other_id].topic,
                            detail=f"Active records {pair[0]} and {pair[1]} are explicitly marked as conflicting.",
                        )
                    )

    return report
