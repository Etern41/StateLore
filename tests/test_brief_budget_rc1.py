from __future__ import annotations

import json
from pathlib import Path

import pytest

from statelore.brief import BriefResult, brief_json_document, format_brief_text
from statelore.cli import main
from statelore.git_info import AncestorCheck
from statelore.model import Handoff, HandoffStatus, RecordKind
from statelore.paths import compute_checkout_id, resolve_project_store_dir
from statelore.store import LoadError, MemoryStore


@pytest.mark.parametrize("output_format", ["text", "json"])
def test_brief_keeps_essential_handoff_and_smaller_link_after_oversized_knowledge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], output_format: str,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setenv("STATELORE_HOME", str(tmp_path / "home"))
    project_id, store_dir, _ = resolve_project_store_dir(workspace)
    store = MemoryStore(store_dir, project_id)
    oversized = store.add_record(kind=RecordKind.FACT, title="Oversized source", body="Oversized narrative. " * 400)
    smaller = store.add_record(kind=RecordKind.DECISION, title="Keep the retry bound", body="Retry at most twice.")
    handoff = store.add_handoff(
        task="restore-work", summary="Comparison prepared", next_step="Check the repair",
        checkout_id=compute_checkout_id(workspace), related_records=[oversized.id, smaller.id],
        achieved=["Baseline captured"], open_work=["Review the recovery report"],
        risks=["Duplicate requests can overwrite results"], evidence=["Evidence marker from the benchmark"],
    )
    budget = 2200
    assert main([
        "--workspace", str(workspace), "--format", output_format,
        "brief", "--task", "restore-work", "--max-chars", str(budget),
    ]) == 0
    rendered = capsys.readouterr().out
    assert len(rendered) <= budget
    assert "Oversized narrative." not in rendered
    if output_format == "json":
        result = json.loads(rendered)
        assert [record["id"] for record in result["active_records"]] == [smaller.id]
        assert result["omitted_records_count"] == 1
        assert oversized.id in result["omitted_record_ids"]
        for field in ("achieved", "open_work", "risks", "evidence"):
            assert result["matched_handoff"][field] == getattr(handoff, field)
    else:
        assert "Retry at most twice." in rendered
        assert "1 knowledge records omitted" in rendered
        assert oversized.id in rendered
        for field in ("achieved", "open_work", "risks", "evidence"):
            assert getattr(handoff, field)[0] in rendered


def _result(budget: int) -> BriefResult:
    return BriefResult(
        project_id="fixture", store_path="fixture/store", workspace_root="fixture/workspace", checkout_id="chk-fixture",
        vcs="git", branch="main", head_sha="a" * 40, dirty_count=0, handoff_status="matched", budget_chars=budget,
        matched_handoff=Handoff(
            id="ho-fixture", task="restore-work", status=HandoffStatus.OPEN,
            summary="Oversized summary. " * 400, next_step="Check the repair",
            created_at="2026-02-01T00:00:00Z", updated_at="2026-02-01T00:00:00Z",
            achieved=["Partial achievement marker", "Oversized achievement. " * 300],
            open_work=["Review the recovery report"], risks=["Duplicate requests can overwrite results"],
            evidence=["Evidence marker from the benchmark"],
        ),
        handoff_ancestry=AncestorCheck(status="no_recorded_sha", detail="No Git revision recorded"),
    )


@pytest.mark.parametrize("output_format", ["text", "json"])
def test_oversized_handoff_groups_keep_next_step_ancestry_and_later_groups(output_format: str) -> None:
    result = _result(1550)
    if output_format == "text":
        text = format_brief_text(result)
        assert "Check the repair" in text
        assert "provenance: no_recorded_sha" in text
        assert "Duplicate requests can overwrite results" in text
        assert "Evidence marker from the benchmark" in text
        assert "Partial achievement marker" not in text
        assert "Oversized summary." not in text
        assert "Handoff fields omitted: summary, achieved." in text
        assert len(text + "\n") <= result.budget_chars
        return

    document = brief_json_document(result)
    assert (document.get("matched_handoff") or {}).get("next_step") == "Check the repair"
    assert document["handoff_ancestry"]["status"] == "no_recorded_sha"
    assert document["matched_handoff"]["risks"] == ["Duplicate requests can overwrite results"]
    assert "achieved" not in document["matched_handoff"]
    assert "summary" not in document["matched_handoff"]
    assert set(document["omitted_handoff_fields"]) == {"summary", "achieved"}
    assert len(json.dumps(document, indent=2, ensure_ascii=False) + "\n") <= result.budget_chars


@pytest.mark.parametrize("output_format", ["text", "json"])
def test_large_diagnostic_does_not_hide_following_warning(output_format: str) -> None:
    result = _result(1500)
    result.load_errors = [
        LoadError("records/large.md", "Verbose diagnostic. " * 300, "record"),
        LoadError("records/small.md", "Invalid timestamp", "record"),
    ]
    if output_format == "text":
        text = format_brief_text(result)
        assert "load_errors=2" in text
        assert "records/small.md: Invalid timestamp" in text
        assert "Verbose diagnostic." not in text
        assert len(text + "\n") <= result.budget_chars
        return

    document = brief_json_document(result)
    assert document["diagnostic_counts"]["load_errors"] == 2
    assert [error["path"] for error in document.get("load_errors", [])] == ["records/small.md"]
    assert len(json.dumps(document, indent=2, ensure_ascii=False) + "\n") <= result.budget_chars


def test_minimum_budget_preserves_unknown_operation_and_revision() -> None:
    result = _result(500)
    result.operational_status = "unknown"
    result.operational_notice = "Checkpoint status could not be verified."
    result.store_notice = "Approval not verified for the requested store."
    result.withheld_count = 9
    result.related_unavailable = 2
    result.security_advisories = ["Withheld record"]
    result.load_errors = [LoadError("records/small.md", "Invalid timestamp", "record")]
    result.stale_path_warnings = ["A stored path is missing"]

    document = brief_json_document(result)
    assert len(json.dumps(document, indent=2, ensure_ascii=False) + "\n") <= 500
    assert document.get("operational_status") == "unknown"
    assert (document.get("handoff_ancestry") or {}).get("status") == "no_recorded_sha"
    assert document["diagnostic_counts"]["withheld"] == 9
    assert document["diagnostic_counts"]["related_unavailable"] == 2
    assert "interrupted" not in document["diagnostic_counts"]

    text = format_brief_text(result)
    assert len(text + "\n") <= 500
    assert "operational_status=unknown" in text
    assert "provenance: no_recorded_sha" in text
    assert "withheld=9" in text
    assert "related_unavailable=2" in text
    assert "interrupted=True" not in text


def test_minimum_budget_never_detaches_handoff_details_from_blocked_status() -> None:
    result = BriefResult(
        project_id="fixture", store_path="fixture/store", workspace_root="fixture/workspace",
        checkout_id="fixture", vcs="git", branch="main", head_sha="a" * 40, dirty_count=0,
        handoff_status="matched", handoff_ancestry=AncestorCheck(status="no_recorded_sha"), budget_chars=500,
        matched_handoff=Handoff(
            id="ho-" + "i" * 14, task="t" * 14, status=HandoffStatus.BLOCKED,
            summary="x" * 3000, next_step="Wait", risks=["Cannot continue without input."],
            created_at="2026-02-01T00:00:00Z", updated_at="2026-02-01T00:00:00Z",
        ),
    )
    document = brief_json_document(result)
    handoff = document.get("matched_handoff") or {}
    assert not handoff or handoff["status"] == "blocked"
    assert len(json.dumps(document, indent=2, ensure_ascii=False) + "\n") <= 500
