"""Frozen handoff comparison against Git metadata and a strong Markdown recipe."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from benchmarks.resume_acceptance import Fixture

CASES = {
    "intact": (True, True, True),
    "same_status_changed_bytes": (True, False, False),
    "missing_untracked": (False, False, False),
    "changed_staged_blob": (True, False, False),
    "named_ignored_override": (True, False, False),
    "different_branch_same_commit": (False, False, False),
}


def capture(fixture: Fixture, *, strong: bool) -> dict[str, Any]:
    # The manual baseline gets both its own timestamped task note and the
    # exact relevant paths. Its comparison uses independent Git index output.
    state: dict[str, Any] = {
        "branch": fixture.git("branch", "--show-current"),
        "head": fixture.git("rev-parse", "HEAD"),
        "status": fixture.git("status", "--porcelain=v1", "--untracked-files=all"),
    }
    if strong:
        state["index"] = fixture.git("ls-files", "-s", "--", "artifact.txt")
        paths = ["artifact.txt", "new.txt", "named.log"]
        state["files"] = {
            name: hashlib.sha256((fixture.repo / name).read_bytes()).hexdigest()
            if (fixture.repo / name).exists() else None
            for name in paths
        }
    return state


def trial(f: Fixture, scenario: str) -> tuple[bool, bool, bool]:
    artifact = f.repo / "artifact.txt"
    artifact.write_text("staged A\n", encoding="utf-8")
    f.git("add", "artifact.txt")
    artifact.write_text("draft A\n", encoding="utf-8")
    new = f.repo / "new.txt"
    new.write_text("untracked work\n", encoding="utf-8")
    (f.repo / ".git/info/exclude").write_text("/named.log\n", encoding="utf-8")
    evidence = f.repo / "named.log"
    evidence.write_text("prior result A\n", encoding="utf-8")
    before = [capture(f, strong=False), capture(f, strong=True)]
    f.handoff("--path", "named.log")
    if scenario == "same_status_changed_bytes":
        original = artifact.stat()
        artifact.write_text("draft B\n", encoding="utf-8")
        os.utime(artifact, ns=(original.st_atime_ns, original.st_mtime_ns))
    elif scenario == "missing_untracked":
        new.unlink()
    elif scenario == "changed_staged_blob":
        artifact.write_text("staged B\n", encoding="utf-8")
        f.git("add", "artifact.txt")
        artifact.write_text("draft A\n", encoding="utf-8")
    elif scenario == "named_ignored_override":
        evidence.write_text("prior result B\n", encoding="utf-8")
    elif scenario == "different_branch_same_commit":
        f.git("checkout", "-b", "other")
    after = [capture(f, strong=False), capture(f, strong=True)]
    return before[0] == after[0], before[1] == after[1], bool(f.cli("resume-context", "--task", "ship"))


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="statelore-wip-compare-") as directory:
        for name, expected in CASES.items():
            output = trial(Fixture(Path(directory) / name), name)
            if output != expected:
                raise RuntimeError(f"{name}: expected {expected}; observed {output}")
            print(json.dumps({"scenario": name, "git_metadata": output[0], "strong_markdown": output[1], "rc5": output[2]}))


if __name__ == "__main__":
    main()
