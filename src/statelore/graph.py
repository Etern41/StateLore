"""Transitive supersedes resolution, cycle detection, and structural conflict analysis."""

from __future__ import annotations

from collections import defaultdict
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

    kind: str  # competing_topic | explicit_conflict | unverified_override | cycle_member
    record_ids: tuple[str, ...]
    topic: str | None
    detail: str


@dataclass
class KnowledgeGraphReport:
    """Resolved effective state of a set of knowledge records."""

    active_records: list[KnowledgeRecord] = field(default_factory=list)
    superseded_by: dict[str, str] = field(default_factory=dict)  # old_id -> terminal active/latest superseder
    supersedes_chains: dict[str, list[str]] = field(default_factory=dict)
    cycles: list[list[str]] = field(default_factory=list)
    dangling_supersedes: list[tuple[str, str]] = field(default_factory=list)  # (record_id, missing_target_id)
    conflicts: list[ConflictNotice] = field(default_factory=list)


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

    # Build directed graph: old_id -> [newer_ids that supersede old_id]
    # And track forward edges: newer_id -> [old_ids it supersedes]
    forward: dict[str, list[str]] = {}
    reverse: dict[str, list[str]] = defaultdict(list)

    for rec in sorted(records, key=lambda r: r.id):
        targets: list[str] = []
        for target_id in rec.supersedes:
            if target_id == rec.id:
                report.cycles.append([rec.id, rec.id])
                continue
            if target_id not in by_id:
                report.dangling_supersedes.append((rec.id, target_id))
                continue
            targets.append(target_id)
            reverse[target_id].append(rec.id)
        forward[rec.id] = targets

    # Detect cycles in forward supersedes graph using deterministic 3-color DFS
    color: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=visited
    cycle_nodes: set[str] = set()
    seen_cycle_keys: set[tuple[str, ...]] = set()

    def dfs(node: str, stack: list[str]) -> None:
        color[node] = 1
        stack.append(node)
        for nxt in forward.get(node, ()):
            st = color.get(nxt, 0)
            if st == 1:
                idx = stack.index(nxt)
                cyc = [*stack[idx:], nxt]
                norm_key = tuple(sorted(set(cyc)))
                if norm_key not in seen_cycle_keys:
                    seen_cycle_keys.add(norm_key)
                    report.cycles.append(cyc)
                cycle_nodes.update(cyc)
            elif st == 0:
                dfs(nxt, stack)
        stack.pop()
        color[node] = 2

    for rec_id in sorted(by_id):
        if color.get(rec_id, 0) == 0:
            dfs(rec_id, [])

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
        if rec.status not in {RecordStatus.ACTIVE, RecordStatus.DISPUTED}:
            continue
        for target_id in forward.get(rec.id, ()):
            target = by_id[target_id]
            if (
                target.confidence == Confidence.VERIFIED
                and CONFIDENCE_RANK[rec.confidence] < CONFIDENCE_RANK[target.confidence]
            ):
                blocked_edges.add((rec.id, target_id))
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

    # Compute transitive supersession: an active (non-retracted, non-archived) record
    # transitively supersedes every record reachable through valid forward edges,
    # unless the edge is blocked as an unverified override or part of a cycle.
    eligible_roots = [
        rec
        for rec in sorted(records, key=lambda r: (chronological_rank(r.updated_at), r.id), reverse=True)
        if rec.status == RecordStatus.ACTIVE and rec.id not in cycle_nodes
    ]

    for root in eligible_roots:
        # BFS/DFS down forward edges to mark transitively superseded records
        queue: list[tuple[str, list[str]]] = [(root.id, [root.id])]
        visited: set[str] = {root.id}
        while queue:
            curr_id, path = queue.pop(0)
            for older_id in forward.get(curr_id, ()):
                if older_id in visited or older_id in cycle_nodes:
                    continue
                if (curr_id, older_id) in blocked_edges:
                    continue
                visited.add(older_id)
                chain = [*path, older_id]
                if older_id not in report.superseded_by:
                    report.superseded_by[older_id] = root.id
                    # Store chain from older -> ... -> terminal active superseder
                    report.supersedes_chains[older_id] = list(reversed(chain))
                queue.append((older_id, chain))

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
