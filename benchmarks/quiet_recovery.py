"""Measure the early exit for a known dirty checkout using disposable fixtures."""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from benchmarks.rc_performance import write_fixture
from benchmarks.resume_acceptance import Fixture

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-src", type=Path, required=True)
    args = parser.parse_args()
    baseline = args.baseline_src.resolve()
    data = {}
    with tempfile.TemporaryDirectory(prefix="statelore-quiet-") as temp:
        for count in (100, 1_000):
            fixture = Fixture(Path(temp) / str(count))
            fixture.handoff()
            store = next(Path(fixture.env["STATELORE_HOME"]).rglob("handoffs")).parent
            write_fixture(store, fixture.repo, count, fixture.git("rev-parse", "HEAD"), False)
            (fixture.repo / "untracked.txt").write_text("new state", encoding="utf-8")
            timings: dict[str, list[float]] = {"rc3_receipt": [], "rc4_quiet": []}
            for repeat in range(13):
                for name, path, command in (
                    ("rc3_receipt", baseline, "resume-check"),
                    ("rc4_quiet", ROOT / "src", "resume-context"),
                ):
                    env = {**fixture.env, "PYTHONPATH": str(path)}
                    start = time.perf_counter_ns()
                    raw = subprocess.check_output(
                        [sys.executable, "-m", "statelore", "--format", "json", command, "--task", "known-task"],
                        cwd=fixture.repo,
                        env=env,
                        text=True,
                    )
                    elapsed = (time.perf_counter_ns() - start) / 1e6
                    result = json.loads(raw)
                    if command == "resume-check":
                        if result.get("status") != "review_required" or "worktree_changed_or_dirty" not in result["reasons"]:
                            raise RuntimeError(f"baseline failed to report the dirty checkout: {result}")
                    elif result:
                        raise RuntimeError("quiet path emitted non-empty context for a dirty checkout")
                    if repeat:
                        timings[name].append(elapsed)
            data[count] = {
                name: {"median_ms": round(statistics.median(values), 2), "raw_ms": [round(x, 2) for x in values]}
                for name, values in timings.items()
            }
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
