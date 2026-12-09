"""Small machine-readable verdict about continuation, not execution authority."""
from __future__ import annotations

from typing import TYPE_CHECKING, Literal, TypedDict

from statelore.model import HandoffStatus

if TYPE_CHECKING:
    from statelore.brief import BriefResult


class ContinuationReceipt(TypedDict):
    schema_version: int
    status: Literal["context_found", "review_required", "not_ready", "no_context"]
    reasons: list[str]
    handoff_id: str | None
    grants_authorization: Literal[False]


def continuation_receipt(
    result: BriefResult, *, store_unavailable: bool = False, current_worktree_digest: str | None = None,
    staged_commit_verified: bool = False,
) -> ContinuationReceipt:
    """Summarize only evidence checks; never emit historical instructions."""
    receipt: ContinuationReceipt = {
        "schema_version": 1,
        "status": "not_ready",
        "reasons": [],
        "handoff_id": None,
        "grants_authorization": False,
    }
    handoff = result.matched_handoff
    reasons = receipt["reasons"]
    if store_unavailable:
        reasons.append("store_unavailable")
    elif result.operational_status is not None:
        receipt["status"] = "review_required"
        reasons.append(f"continuation_{result.operational_status}")
    elif result.load_errors:
        reasons.append("store_incomplete")
    elif result.handoff_status == "none":
        receipt["status"] = "no_context"
        reasons.append("no_open_handoff")
    elif result.handoff_status != "matched" or handoff is None:
        reasons.append(f"handoff_{result.handoff_status}")
    elif handoff.status != HandoffStatus.OPEN:
        reasons.append(f"handoff_{handoff.status.value}")
    else:
        receipt["handoff_id"] = handoff.id
        receipt["status"] = "review_required"
        ancestry = result.handoff_ancestry
        if result.vcs == "git" and not staged_commit_verified:
            if ancestry is None or ancestry.status != "exact":
                reasons.append("revision_requires_review")
            if not result.dirty_known:
                reasons.append("worktree_unknown")
            elif handoff.worktree_digest:
                if current_worktree_digest != handoff.worktree_digest:
                    reasons.append("worktree_changed_or_dirty")
            elif result.dirty_count or handoff.dirty_count or handoff.paths:
                # A count is not a content fingerprint. Named artifacts need evidence too.
                reasons.append("worktree_changed_or_dirty")
        if result.stale_path_warnings:
            reasons.append("evidence_requires_review")
        if result.task_conflict:
            reasons.append("knowledge_conflict")
        if result.related_omitted or result.related_unavailable:
            reasons.append("linked_evidence_incomplete")
        if result.withheld_count:
            reasons.append("memory_withheld")
        if not reasons:
            receipt["status"] = "context_found"
    return receipt
