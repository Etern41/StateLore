"""End-to-end CLI timing of a frozen synthetic StateLore corpus."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import math
import os
import platform
import random
import re
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from functools import partial
from pathlib import Path

BASELINE = "5b16000709d942db57e03d76c6f6e4e979971e53"
HERE = Path(__file__).resolve().parent
SEED = 20261130
FIXED_TIME = "2026-01-01T00:00:00Z"
OPS = ("startup", "empty_hook", "unchanged_hook", "resume", "query", "note", "handoff")
HOOK = ["hook", "--app", "codex", "--event", "recover", "--integration-id", "statelore-lifecycle"]


class ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("page_fault_count", wintypes.DWORD),
        *[
            (key, ctypes.c_size_t)
            for key in (
                "peak_working_set",
                "working_set",
                "quota_peak_paged",
                "quota_paged",
                "quota_peak_nonpaged",
                "quota_nonpaged",
                "pagefile",
                "peak_pagefile",
            )
        ],
    ]


def process_metrics(proc):
    if sys.platform != "win32":
        return {}
    handle = wintypes.HANDLE(int(proc._handle))
    metrics = {}
    times = [ctypes.c_ulonglong() for _ in range(4)]
    if ctypes.windll.kernel32.GetProcessTimes(handle, *(ctypes.byref(item) for item in times)):
        metrics["python_cpu_ms"] = (times[2].value + times[3].value) / 10_000
    memory = ProcessMemoryCounters()
    memory.cb = ctypes.sizeof(memory)
    if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.cb):
        metrics["python_peak_rss_bytes"] = memory.peak_working_set
    return metrics


def timed_run(command, *, env, cwd, stdin=None):
    started = time.perf_counter_ns()
    with subprocess.Popen(
        command,
        env=env,
        cwd=cwd,
        text=True,
        encoding="utf-8",
        stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as proc:
        stdout, stderr = proc.communicate(stdin, timeout=180)
        wall_ms = (time.perf_counter_ns() - started) / 1_000_000
        metrics = process_metrics(proc)
    if proc.returncode or stderr:
        raise RuntimeError(f"{command} failed ({proc.returncode}): {stderr}")
    return stdout, {"wall_ms": wall_ms, "stdout_bytes": len(stdout.encode()), **metrics}


def write_fixture(store, workspace, count, sha, shared_topics):
    from statelore.model import Confidence, Handoff, HandoffStatus, KnowledgeRecord, RecordKind, RecordStatus
    from statelore.paths import compute_checkout_id

    rng = random.Random(SEED)  # noqa: S311 - deterministic synthetic data
    started = time.perf_counter_ns()
    digest = hashlib.sha256()
    sizes = []
    for index in range(count):
        record_id = f"rec-fixture-{index:05d}"
        shared = index < 3
        archived = index % 10 == 9
        section = ["storage", "latency", "platform", "testing", "review", "release"]
        topic = "storage" if shared else rng.choice(section)
        noun = rng.choice(["checks", "markers", "snapshots", "constraints", "measurements"])
        record = KnowledgeRecord(
            id=record_id,
            kind=(RecordKind.DECISION, RecordKind.NEGATIVE_RESULT, RecordKind.ERROR)[index % 3] if shared else RecordKind.FACT,
            status=RecordStatus.ARCHIVED if archived else RecordStatus.ACTIVE,
            confidence=Confidence.OBSERVED,
            title="Metadata reconciliation with journaled checkpoints" if shared else f"{topic.capitalize()} {noun} {index}",
            body=(
                f"{topic.capitalize()} {noun} were observed in an isolated workspace. "
                f"Update the baseline after collecting fresh evidence. The recording references case {index}. "
            )
            * rng.randrange(1, 6),
            topic=topic if shared_topics or shared else f"{topic}-{index:05d}",
            created_at=FIXED_TIME,
            updated_at=FIXED_TIME,
        )
        subdir = Path("archive/records") if archived else Path("records")
        name = subdir / f"{record_id}.md"
        content = record.to_markdown().encode()
        digest.update(name.as_posix().encode() + b"\0" + content)
        (store / name).write_bytes(content)
        sizes.append(len(content))
    if count:
        handoff = Handoff(
            id="ho-fixture",
            task="known-task",
            status=HandoffStatus.OPEN,
            summary="Checkpoint saved after the latency audit.",
            next_step="Restore the reference scenario and compare its output.",
            created_at=FIXED_TIME,
            updated_at=FIXED_TIME,
            checkout_id=compute_checkout_id(workspace),
            branch="main",
            head_sha=sha,
            ancestor_sha=sha,
            related_records=[f"rec-fixture-{index:05d}" for index in range(min(count, 3))],
        )
        (store / "handoffs/ho-fixture.md").write_bytes(handoff.to_markdown().encode())
    return {
        "fixture_records_sha256": digest.hexdigest(),
        "active": count - count // 10,
        "archived": count // 10,
        "handoffs": int(count > 0),
        "record_bytes_total": sum(sizes),
        "record_bytes_min": min(sizes, default=0),
        "record_bytes_max": max(sizes, default=0),
        "fixture_write_ms": (time.perf_counter_ns() - started) / 1_000_000,
    }


def percentile(values, q):
    ordered = sorted(values)
    return ordered[math.ceil(len(ordered) * q) - 1]


def summarize(samples):
    values = [sample["wall_ms"] for sample in samples]
    center = statistics.median(values)
    summary = {
        "n": len(values),
        "p50_ms": center,
        "p95_ms": percentile(values, 0.95),
        "mad_ms": statistics.median(abs(value - center) for value in values),
        "min_ms": min(values),
        "max_ms": max(values),
    }
    for key in ("python_cpu_ms", "python_peak_rss_bytes"):
        metric = [sample[key] for sample in samples if key in sample]
        if metric:
            summary[f"{key}_p50"] = statistics.median(metric)
            summary[f"{key}_p95"] = percentile(metric, 0.95)
    return summary


def directory_size(path):
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def run_operation(run, operation, count, repetition, args, hook_payload):
    if operation == "startup":
        stdout, sample = run(["--version"], startup=True)
        if not stdout.strip().startswith("statelore "):
            raise RuntimeError(f"Unexpected startup response: {stdout}")
    elif operation in {"empty_hook", "unchanged_hook"}:
        stdout, sample = run(HOOK, hook_payload)
        if json.loads(stdout) != {}:
            raise RuntimeError(f"Expected no memory payload for {operation}: {stdout}")
    else:
        title = f"Synthetic write case {repetition}"
        commands = {
            "resume": ["brief", "--task", "known-task"],
            "query": ["search", "metadata reconciliation", "--limit", "5"],
            "note": ["note", "--kind", "fact", "--title", title, "--body", "Review the updated fixture.", "--topic", "testing"],
            "handoff": [
                "handoff",
                "--task",
                f"new-task-{repetition + args.warmups}",
                "--summary",
                title,
                "--next-step",
                "Compare the timing distributions.",
            ],
        }[operation]
        stdout, sample = run(commands)
        payload = json.loads(stdout)
        if operation == "resume":
            actual = (payload.get("matched_handoff") or {}).get("id")
            expected = "ho-fixture" if count else None
            sample["returned_handoff"] = actual
            sample["handoff_status"] = payload.get("handoff_status")
            sample["returned_records"] = len(payload.get("active_records") or [])
            if actual != expected and not args.shared_topics:
                raise RuntimeError(f"Unexpected resume ID at scale {count}: {actual} (should be {expected}): {stdout}")
        if operation == "query":
            actual = {record.get("id") for record in payload.get("matches", [])}
            expected = {f"rec-fixture-{index:05d}" for index in range(min(count, 3))}
            if actual != expected:
                raise RuntimeError(f"Unexpected query result at scale {count}: {stdout}")
            sample["returned_matches"] = sorted(actual)
        if operation in {"note", "handoff"} and not payload.get("id"):
            raise RuntimeError(f"Missing new item in {operation} output: {stdout}")
    return sample


def measure(args, base, count, selected, results, save):
    root = base / str(count)
    project = root / "project"
    project.mkdir(parents=True)
    env = {key: value for key, value in os.environ.items() if not key.startswith(("STATELORE_", "GIT_", "PYTHON"))}
    env.update(
        {
            "STATELORE_HOME": str(root / "isolated-statelore-home"),
            "PYTHONPATH": str(args.src),
            "PYTHONPYCACHEPREFIX": str(base / "pycache"),
            "PYTHONUTF8": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Benchmark",
            "GIT_COMMITTER_NAME": "Benchmark",
            "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
            "GIT_AUTHOR_DATE": FIXED_TIME,
            "GIT_COMMITTER_DATE": FIXED_TIME,
        }
    )
    (project / "README.md").write_bytes(b"# Benchmark fixture\n")

    def git(*argv):
        return subprocess.run(["git", *argv], cwd=project, env=env, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()

    git("init", "--initial-branch=main", "--quiet")
    git("add", "README.md")
    git("commit", "--quiet", "-m", "Benchmark fixture")
    sha = git("rev-parse", "HEAD")
    profile_path = root / "profile.json"
    prefix = [sys.executable, "-m", "statelore"]
    if args.profile:
        env["STATELORE_BENCH_PROFILE"] = str(profile_path)
        prefix = [sys.executable, str(HERE / "_rc_profile_cli.py")]

    def run(commands, stdin=None, *, startup=False):
        argv = prefix if startup else [*prefix, "--format", "json", "--workspace", str(project)]
        stdout, stats = timed_run([*argv, *commands], env=env, cwd=project, stdin=stdin)
        if args.profile:
            stats.update(json.loads(profile_path.read_text(encoding="utf-8")))
        return stdout, stats

    stdout, initialization = run(["init"])
    initialized = json.loads(stdout)
    store = Path(initialized["store"]).resolve()
    if not store.is_relative_to(root):
        raise RuntimeError(f"Expected the project store within isolated run root, got {store}")
    corpus = write_fixture(store, project, count, sha, args.shared_topics)
    result = {"fixture": corpus, "init": initialization, "workspace_git_sha": sha, "operations": {}}
    results[str(count)] = result
    session_state = root / "isolated-statelore-home/config/lifecycle/sessions.json"
    hook_payload = json.dumps({"cwd": str(project), "hook_event_name": "SessionStart", "source": "startup", "session_id": "bench-session"})
    if count or ("unchanged_hook" in selected and "empty_hook" not in selected):
        stdout, _ = run(HOOK, hook_payload)
        payload = json.loads(stdout)
        if bool(payload) != bool(count):
            raise RuntimeError(f"Unexpected initial hook response at scale {count}: {payload}")

    for operation in selected:
        samples = []
        for repetition in range(-args.warmups, args.repetitions):
            if operation == "empty_hook":
                session_state.unlink(missing_ok=True)
            before = session_state.stat().st_mtime_ns if session_state.exists() else None
            sample = run_operation(run, operation, count, repetition, args, hook_payload)
            after = session_state.stat().st_mtime_ns if session_state.exists() else None
            sample["lifecycle_file_modified"] = before != after
            if repetition >= 0:
                samples.append(sample)
            if repetition >= 0 and (repetition in {0, args.repetitions - 1} or repetition % 5 == 4):
                result["operations"][operation] = {"raw": samples, "summary": summarize(samples)}
                save()
        summary = result["operations"][operation]["summary"]
        print(f"{count:5d} {operation:16s} n={summary['n']:2d} {summary['p50_ms']:.1f}/{summary['p95_ms']:.1f} ms", flush=True)
    if args.profile and not args.skip_algorithm:
        result["internal"] = {}
        for name in ("resume-algorithm", "query-algorithm", "index-build"):
            samples = []
            for repetition in range(-args.warmups, args.repetitions):
                stdout, sample = run(["internal", name, str(store), initialized["project_id"], str(project)], startup=True)
                if repetition >= 0:
                    samples.append({**sample, "output": json.loads(stdout)})
            result["internal"][name] = {"raw": samples, "inside_process": summarize([{**sample, "wall_ms": sample["inside_process_ms"]} for sample in samples])}
    result["derived_store_cache_bytes"] = directory_size(store / "cache")
    if args.probe_baseline_cache and count:
        index = store / "cache/index.json"
        canonical = store / "records/rec-fixture-00000.md"
        with canonical.open("ab") as stream:
            stream.write(b"\nSynthetic cache freshness tracer.\n")
        probes = result["cache_probes"] = {}
        for condition in ("stale", "corrupt"):
            if condition == "corrupt":
                index.write_bytes(b"{ invalid JSON")
            stdout, sample = run(["search", "cache freshness tracer", "--limit", "5"])
            matches = [record["id"] for record in json.loads(stdout)["matches"]]
            if matches != ["rec-fixture-00000"]:
                raise RuntimeError(f"Unexpected {condition} baseline query: {matches}")
            probes[condition] = {"matches": matches, **sample}
    result["derived_home_cache_bytes"] = directory_size(root / "isolated-statelore-home/cache")
    save()


def save_report(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False) as stream:
        temp_path = Path(stream.name)
        json.dump(data, stream, indent=2)
        stream.write("\n")
    temp_path.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, required=True, help="Source directory containing statelore/ from the measured Git archive")
    parser.add_argument("--commit", required=True, help="Full SHA of the measured Git archive")
    parser.add_argument("--fixture-src", type=Path, help="0.2.0 archive src directory for canonical fixture serialization")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scales", type=int, nargs="+", default=(0, 100, 1000))
    parser.add_argument("--repetitions", type=int, default=30)
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--shared-topics", action="store_true", help="Use a separate large-conflict-group scenario")
    parser.add_argument("--profile", action="store_true", help="Instrument separate CLI and in-process run")
    parser.add_argument("--probe-baseline-cache", action="store_true", help="Check legacy derived JSON staleness and corruption")
    parser.add_argument("--skip-algorithm", action="store_true", help="Omit optional internal profile timings")
    parser.add_argument("--ops", choices=OPS, nargs="+", default=OPS)
    args = parser.parse_args()
    args.src = args.src.resolve()
    args.out = args.out.resolve()
    args.commit = args.commit.lower()
    if re.fullmatch(r"[0-9a-f]{40}", args.commit) is None:
        parser.error("--commit must be a full 40-digit Git SHA")
    if args.fixture_src is None and args.commit != BASELINE:
        parser.error("candidate runs require --fixture-src from the pinned 0.2.0 archive")
    fixture_source = (args.fixture_src or args.src).resolve()
    for source in (args.src, fixture_source):
        if not (source / "statelore/__main__.py").is_file():
            parser.error(f"expected a statelore source package in {source}")
    if args.repetitions < 1 or args.warmups < 0 or min(args.scales) < 0:
        parser.error("provide positive repetitions and nonnegative warmups and scales")
    if args.probe_baseline_cache and (not args.profile or args.skip_algorithm or args.commit != BASELINE):
        parser.error("--probe-baseline-cache requires the 0.2.0 baseline, --profile, and internal algorithm timing")
    sys.path.insert(0, str(fixture_source))
    data = {
        "shared_topics": args.shared_topics,
        "profile": args.profile,
        "commit": args.commit,
        "fixture_seed": SEED,
        "fixture_serializer_commit": BASELINE,
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "python": sys.version,
        "sqlite": sqlite3.sqlite_version,
        "git": subprocess.check_output(["git", "--version"], text=True).strip(),
        "repetitions": args.repetitions,
        "discarded_warmups": args.warmups,
        "cache_definition": "fresh child every invocation, warm OS file and bytecode caches; no cache eviction",
        "writes_definition": "unique real writes, retained between invocations; note and handoff increase corpus cardinality by the reported repetition counts",
        "empty_definition": "cold lifecycle state for every first startup event on 0 records, warm OS cache",
        "stdout_bytes": "UTF-8 length after newline normalization",
        "metrics_scope": "wall time covers CLI process launch, child process wait and pipe I/O; Python CPU/RSS exclude descendant Git",
        "results": {},
    }
    save = partial(save_report, args.out, data)
    save()
    with tempfile.TemporaryDirectory(prefix="statelore-perf-") as directory:
        base = Path(directory)
        for count in dict.fromkeys(args.scales):
            selected = [op for op in OPS if op in args.ops and (count == 0 or op not in {"startup", "empty_hook"})]
            if selected:
                measure(args, base, count, selected, data["results"], save)


if __name__ == "__main__":
    main()
