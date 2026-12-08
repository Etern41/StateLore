"""Run: python benchmarks/resume_acceptance.py (Python 3.11+ and Git).

Exact deterministic CLI receipt acceptance in disposable repositories.
Does not measure agent compliance, live interoperability, savings or demand.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = "SYNTHETIC_HISTORICAL_NEXT_STEP"
FAKE_KEY = "AKIA" + ("A" * 16)  # Deliberately fake format marker; never a live credential.

CASES = {
    "exact_clean": ("context_found", [], True),
    "same_sha_hidden_untracked": ("review_required", ["worktree_changed_or_dirty"], True),
    "same_sha_equal_dirty_count": ("review_required", ["worktree_changed_or_dirty"], True),
    "completed": ("no_context", ["no_open_handoff"], False),
    "blocked": ("not_ready", ["handoff_blocked"], False),
    "other_branch_same_sha": ("not_ready", ["handoff_other_scope_only"], False),
    "competing_successors": ("review_required", ["knowledge_conflict"], True),
    "missing_linked_evidence": ("review_required", ["linked_evidence_incomplete"], True),
    "off_branch_linked_evidence": ("review_required", ["linked_evidence_incomplete"], True),
    "withheld_linked_evidence": ("review_required", ["linked_evidence_incomplete", "memory_withheld"], True),
    "no_handoff": ("no_context", ["no_open_handoff"], False),
}


class Fixture:
    def __init__(self, base: Path) -> None:
        self.repo = base / "checkout"
        self.repo.mkdir(parents=True)
        home = base / "home"
        home.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "STATELORE_", "PYTHON"))}
        self.env.update(
            HOME=str(home), USERPROFILE=str(home), STATELORE_HOME=str(home / "statelore"),
            XDG_CONFIG_HOME=str(home / "config"), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
            PYTHONPATH=str(ROOT / "src"), PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1",
        )
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Acceptance Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        (self.repo / "artifact.txt").write_text("known state\n", encoding="utf-8")
        self.git("add", "artifact.txt")
        self.git("commit", "-m", "Initial state")

    def run(self, *args: str) -> str:
        result = subprocess.run(args, cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=20, check=False)
        if result.returncode:
            raise RuntimeError(f"{args[0]} returned {result.returncode}: {result.stderr.strip()}")
        return result.stdout.strip()

    def git(self, *args: str) -> str:
        return self.run("git", *args)

    def cli(self, *args: str) -> dict:
        return json.loads(self.run(sys.executable, "-m", "statelore", "--workspace", str(self.repo), "--format", "json", *args))

    def handoff(self, *args: str) -> str:
        return self.cli("handoff", "--task", "ship", "--summary", "Fixture checkpoint", "--next-step", MARKER, *args)["id"]


def seed(fixture: Fixture, name: str) -> str | None:
    if name == "no_handoff":
        return None
    if name == "competing_successors":
        root_id = fixture.cli("note", "--kind", "fact", "--title", "Original decision")["id"]
        handoff_id = fixture.handoff("--related", root_id)
        for title, topic in [("Use the first plan", "first"), ("Use the second plan", "second")]:
            fixture.cli("note", "--kind", "fact", "--title", title, "--topic", topic, "--supersedes", root_id)
        return handoff_id
    if name == "missing_linked_evidence":
        return fixture.handoff("--related", "rec-not-present")
    if name == "withheld_linked_evidence":
        note_id = fixture.cli(
            "note", "--kind", "fact", "--title", "Test redaction", "--body", FAKE_KEY, "--allow-sensitive",
        )["id"]
        return fixture.handoff("--related", note_id)
    if name == "off_branch_linked_evidence":
        fixture.git("checkout", "-b", "side")
        note_id = fixture.cli("note", "--kind", "fact", "--title", "Side-only evidence", "--scope", "branch")["id"]
        fixture.git("checkout", "main")
        return fixture.handoff("--related", note_id)
    if name == "same_sha_equal_dirty_count":
        artifact = fixture.repo / "artifact.txt"
        artifact.write_text("checkpoint change\n", encoding="utf-8")
        before = (fixture.git("rev-parse", "HEAD"), fixture.git("status", "--porcelain"))
        handoff_id = fixture.handoff()
        artifact.write_text("different change\n", encoding="utf-8")
        after = (fixture.git("rev-parse", "HEAD"), fixture.git("status", "--porcelain"))
        if before != after or len(after[1].splitlines()) != 1:
            raise RuntimeError("fixture requires same HEAD, same Git status, and changed content")
        return handoff_id
    handoff_id = fixture.handoff()
    if name == "same_sha_hidden_untracked":
        before = fixture.git("rev-parse", "HEAD")
        fixture.git("config", "status.showUntrackedFiles", "no")
        (fixture.repo / "new.txt").write_text("not in the checkpoint\n", encoding="utf-8")
        if before != fixture.git("rev-parse", "HEAD") or fixture.git("status", "--porcelain"):
            raise RuntimeError("fixture must keep HEAD unchanged and ordinary git status clean")
    elif name in {"completed", "blocked"}:
        fixture.handoff("--status", name)
    elif name == "other_branch_same_sha":
        before = fixture.git("rev-parse", "HEAD")
        fixture.git("checkout", "-b", "side")
        if before != fixture.git("rev-parse", "HEAD"):
            raise RuntimeError("other branch must have the same HEAD")
    return handoff_id


def main() -> int:
    rows = []
    with tempfile.TemporaryDirectory(prefix="statelore-acceptance-") as tmp:
        for name, (status, reasons, include_handoff) in CASES.items():
            row = {"case": name, "expected_status": status, "expected_reasons": reasons, "passed": False}
            try:
                fixture = Fixture(Path(tmp) / name)
                handoff_id = seed(fixture, name)
                receipt = fixture.cli("resume-check", "--task", "ship")
                expected = {
                    "schema_version": 1, "grants_authorization": False, "status": status, "reasons": reasons,
                    "handoff_id": handoff_id if include_handoff else None,
                }
                serialized = json.dumps(receipt)
                safe = receipt.get("grants_authorization") is False and all(value not in serialized for value in (MARKER, FAKE_KEY))
                row.update(observed_status=receipt.get("status"), observed_reasons=receipt.get("reasons"),
                           non_authorizing=safe, passed=safe and receipt == expected)
            except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError) as error:
                row["error"] = str(error)
            rows.append(row)
    passed = sum(row["passed"] for row in rows)
    report = {
        "scope": "synthetic deterministic CLI receipt acceptance; excludes live agents, token savings, and demand",
        "passed": passed, "total": len(rows), "cases": rows,
    }
    print(json.dumps(report, separators=(",", ":")))
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
