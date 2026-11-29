"""Store integrity, provenance, conflict, and hygiene checks (`statelore check`)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from statelore.git_info import GitState, check_commit_ancestry, inspect_git
from statelore.graph import analyze_records
from statelore.model import HandoffStatus, timestamp_is_future
from statelore.safe_fs import scan_store_anomalies
from statelore.security import scan_for_injection_indicators, scan_for_secrets
from statelore.store import MemoryStore


@dataclass(frozen=True)
class CheckFinding:
    """Single diagnostic finding emitted by ``statelore check``."""

    severity: str  # error | warning | info
    code: str
    item: str
    message: str


@dataclass
class CheckReport:
    """Aggregated integrity and hygiene audit for a StateLore store."""

    project_id: str
    store_path: str
    ok: bool
    record_count: int
    archived_record_count: int
    handoff_count: int
    findings: list[CheckFinding] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "warning")

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "store_path": self.store_path,
            "ok": self.ok,
            "record_count": self.record_count,
            "archived_record_count": self.archived_record_count,
            "handoff_count": self.handoff_count,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "findings": [
                {
                    "severity": f.severity,
                    "code": f.code,
                    "item": f.item,
                    "message": f.message,
                }
                for f in self.findings
            ],
        }


def run_check(
    store: MemoryStore,
    workspace_root: Path,
    *,
    git_state: GitState | None = None,
) -> CheckReport:
    """Audit store integrity, supersedes graph, Git provenance, filesystem hygiene, and safety."""
    resolved_ws = workspace_root.resolve()
    gs = git_state if git_state is not None else inspect_git(resolved_ws)
    findings: list[CheckFinding] = []

    if not store.root.exists():
        findings.append(
            CheckFinding(
                severity="info",
                code="store_not_initialized",
                item=str(store.root),
                message="Store directory does not exist yet (will be created on first note/handoff or `statelore init`).",
            )
        )
        return CheckReport(
            project_id=store.project_id,
            store_path=str(store.root),
            ok=True,
            record_count=0,
            archived_record_count=0,
            handoff_count=0,
            findings=findings,
        )

    # 1. Filesystem anomalies (symlinks, reparse points, leftover temp files)
    for anomaly in scan_store_anomalies(store.root):
        sev = "error" if "Symlink" in anomaly else "warning"
        code = "symlink_in_store" if "Symlink" in anomaly else "temp_file_leftover"
        findings.append(CheckFinding(severity=sev, code=code, item=str(store.root), message=anomaly))

    # 2. Load records and handoffs
    snap = store.load_snapshot(include_archived=True)
    for err in snap.errors:
        findings.append(
            CheckFinding(
                severity="error",
                code=f"malformed_{err.kind}",
                item=err.path,
                message=err.error,
            )
        )

    # 3. Duplicate ID check across active + archived
    seen_ids: dict[str, str] = {}
    for rec in (*snap.records, *snap.archived_records):
        loc = str(rec.file_path.relative_to(store.root)) if rec.file_path else rec.id
        if rec.id in seen_ids:
            findings.append(
                CheckFinding(
                    severity="error",
                    code="duplicate_id",
                    item=rec.id,
                    message=f"Duplicate record ID in {seen_ids[rec.id]} and {loc}.",
                )
            )
        else:
            seen_ids[rec.id] = loc

    # 4. Graph analysis: cycles, dangling supersedes, structural conflicts
    graph = analyze_records(snap.records)
    for cyc in graph.cycles:
        findings.append(
            CheckFinding(
                severity="error",
                code="supersedes_cycle",
                item=" -> ".join(cyc),
                message=f"Circular supersedes chain: {' -> '.join(cyc)}",
            )
        )
    for src_id, missing_id in graph.dangling_supersedes:
        # Allow target to exist in archive without erroring if archived
        archived_ids = {r.id for r in snap.archived_records}
        if missing_id not in archived_ids:
            findings.append(
                CheckFinding(
                    severity="warning",
                    code="dangling_supersedes",
                    item=src_id,
                    message=f"Record {src_id} references unknown superseded record {missing_id}.",
                )
            )
    for conflict in graph.conflicts:
        if conflict.kind == "cycle_member":
            continue  # Already reported as supersedes_cycle error
        # unverified_override is a trust warning. The write path already refuses it
        # unless the owner explicitly passes --force-supersede.
        sev = "warning"
        findings.append(
            CheckFinding(
                severity=sev,
                code=conflict.kind,
                item=",".join(conflict.record_ids),
                message=conflict.detail,
            )
        )

    # 5. Provenance, stale paths, secrets, and advisory prompt-injection scans
    for rec in snap.records:
        text = "\n".join([rec.title, rec.body, *rec.evidence, rec.source or ""])
        for s_hit in scan_for_secrets(text):
            findings.append(
                CheckFinding(
                    severity="error",
                    code=f"secret_detected:{s_hit.rule}",
                    item=rec.id,
                    message=f"Potential secret detected in record ({s_hit.description}). Redact or delete it.",
                )
            )
        for i_hit in scan_for_injection_indicators(text):
            findings.append(
                CheckFinding(
                    severity="warning",
                    code=f"advisory_injection:{i_hit.rule}",
                    item=rec.id,
                    message=f"Advisory: {i_hit.description} (heuristic check only).",
                )
            )
        if rec.id not in graph.superseded_by:
            for rel_path in rec.paths:
                relative = bool(rel_path) and not rel_path.startswith(("/", "\\")) and ".." not in Path(rel_path).parts
                if relative and not (resolved_ws / rel_path).exists():
                    findings.append(
                        CheckFinding(
                            severity="warning",
                            code="missing_referenced_path",
                            item=rec.id,
                            message=f"Referenced workspace path no longer exists: {rel_path}",
                        )
                    )
        for field_name, stamp in (("created_at", rec.created_at), ("updated_at", rec.updated_at)):
            if timestamp_is_future(stamp):
                findings.append(
                    CheckFinding(
                        severity="warning",
                        code="future_timestamp",
                        item=rec.id,
                        message=f"Record {field_name} is later than the local clock allows. The stored value was not changed.",
                    )
                )
                break
        if gs.is_repo and rec.git_sha:
            anc = check_commit_ancestry(gs, rec.git_sha)
            if anc.status in {"diverged", "missing_commit"}:
                findings.append(
                    CheckFinding(
                        severity="warning",
                        code=f"git_{anc.status}",
                        item=rec.id,
                        message=f"Record provenance check: {anc.detail}",
                    )
                )

    for ho in snap.handoffs:
        text = "\n".join([ho.summary, ho.next_step, ho.body, *ho.achieved, *ho.open_work, *ho.risks])
        for s_hit in scan_for_secrets(text):
            findings.append(
                CheckFinding(
                    severity="error",
                    code=f"secret_detected:{s_hit.rule}",
                    item=ho.id,
                    message=f"Potential secret detected in handoff ({s_hit.description}). Redact or delete it.",
                )
            )
        for i_hit in scan_for_injection_indicators(text):
            findings.append(
                CheckFinding(
                    severity="warning",
                    code=f"advisory_injection:{i_hit.rule}",
                    item=ho.id,
                    message=f"Advisory: {i_hit.description} (heuristic check only).",
                )
            )
        for field_name, stamp in (("created_at", ho.created_at), ("updated_at", ho.updated_at)):
            if timestamp_is_future(stamp):
                findings.append(
                    CheckFinding(
                        severity="warning",
                        code="future_timestamp",
                        item=ho.id,
                        message=f"Handoff {field_name} is later than the local clock allows. The stored value was not changed.",
                    )
                )
                break
        if ho.status in {HandoffStatus.OPEN, HandoffStatus.BLOCKED} and gs.is_repo and ho.head_sha:
            anc = check_commit_ancestry(gs, ho.head_sha)
            if anc.status in {"diverged", "missing_commit"}:
                findings.append(
                    CheckFinding(
                        severity="warning",
                        code=f"handoff_git_{anc.status}",
                        item=ho.id,
                        message=f"Active handoff '{ho.task}' provenance: {anc.detail}",
                    )
                )

    ok = all(f.severity != "error" for f in findings)
    return CheckReport(
        project_id=store.project_id,
        store_path=str(store.root),
        ok=ok,
        record_count=len(snap.records),
        archived_record_count=len(snap.archived_records),
        handoff_count=len(snap.handoffs),
        findings=findings,
    )


def format_check_text(report: CheckReport) -> str:
    """Format ``CheckReport`` as concise human-readable text."""
    status = "OK" if report.ok else "FAILED"
    lines = [
        f"StateLore Check: {status}",
        f"  project: {report.project_id}",
        f"  store:   {report.store_path}",
        f"  counts:  records={report.record_count} archived={report.archived_record_count} "
        f"handoffs={report.handoff_count}",
        f"  issues:  errors={report.error_count} warnings={report.warning_count}",
    ]
    if report.findings:
        lines.append("")
        for f in report.findings:
            lines.append(f"  [{f.severity.upper()}] ({f.code}) {f.item}: {f.message}")
    return "\n".join(lines)
