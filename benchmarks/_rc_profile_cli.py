"""Opt-in diagnostic counters for one StateLore invocation."""

import json
import os
import shlex
import sys
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter_ns, process_time_ns

from statelore import safe_fs

counts = Counter()
times = []
inner_lock = safe_fs.store_lock
path = Path(os.environ["STATELORE_BENCH_PROFILE"])
fixture_root = os.path.normcase(str(path.parent) + os.sep)


def audit(event, args):
    if event == "open":
        file, _mode, flags = args
        if isinstance(file, str) and os.path.normcase(file).startswith(fixture_root):
            if flags & (os.O_WRONLY | os.O_RDWR):
                counts["fixture_write_opens"] += 1
            else:
                suffix = Path(file).suffix.lower()
                counts["fixture_read_opens"] += 1
                if os.sep + "cache" + os.sep in os.path.normcase(file):
                    counts["derived_cache_read_opens"] += 1
                if suffix == ".md" and os.sep + "isolated-statelore-home" + os.sep in os.path.normcase(file):
                    counts["canonical_markdown_read_opens"] += 1
    elif event in {"os.scandir", "os.listdir"}:
        (file,) = args
        if isinstance(file, str) and os.path.normcase(file).startswith(fixture_root):
            counts["fixture_directory_enumerations"] += 1
    elif event == "subprocess.Popen":
        executable, argv, _cwd, _env = args
        if not executable:
            executable = argv[0] if isinstance(argv, (list, tuple)) else shlex.split(argv, posix=False)[0].strip('"')
        if Path(os.fsdecode(executable)).stem.lower() == "git":
            counts["git_subprocesses"] += 1
        else:
            counts["other_subprocesses"] += 1


@contextmanager
def timed_lock(root, *args, **kwargs):
    entry = perf_counter_ns()
    with inner_lock(root, *args, **kwargs):
        locked = perf_counter_ns()
        try:
            yield
        finally:
            elapsed = perf_counter_ns() - locked
            times.append(
                {
                    "scope": "lifecycle" if Path(root).name == "config" else "store",
                    "wait_and_setup_ms": (locked - entry) / 1e6,
                    "held_ms_excluding_unlock": elapsed / 1e6,
                }
            )


def main():
    safe_fs.store_lock = timed_lock
    sys.addaudithook(audit)
    from statelore.brief import build_brief
    from statelore.cli import main
    from statelore.git_info import GitState
    from statelore.store import MemoryStore

    started = perf_counter_ns()
    cpu_started = process_time_ns()
    try:
        if sys.argv[1] == "internal":
            name, directory, project_id, workspace = sys.argv[2:]
            store = MemoryStore(Path(directory), project_id)
            if name == "resume-algorithm":
                value = build_brief(store, Path(workspace), task="known-task", git_state=GitState(available=True, is_repo=False))
                print(json.dumps({"matched_handoff": value.matched_handoff.id if value.matched_handoff else None}))
            elif name == "query-algorithm":
                value = store.search_records(query="metadata reconciliation", limit=5)
                print(json.dumps({"matches": [record.id for record, _status in value]}))
            elif name == "index-build":
                index = store.rebuild_index()
                print(json.dumps({"index_bytes": index.stat().st_size}))
            else:
                raise ValueError(name)
            code = 0
        else:
            code = main(sys.argv[1:])
    finally:
        stats = {
            "inside_process_ms": (perf_counter_ns() - started) / 1e6,
            "inside_process_cpu_ms": (process_time_ns() - cpu_started) / 1e6,
            "canonical_markdown_read_opens": counts["canonical_markdown_read_opens"],
            "git_subprocesses": counts["git_subprocesses"],
            "other_subprocesses": counts["other_subprocesses"],
            "fixture_read_opens": counts["fixture_read_opens"],
            "fixture_write_opens": counts["fixture_write_opens"],
            "derived_cache_read_opens": counts["derived_cache_read_opens"],
            "fixture_directory_enumerations": counts["fixture_directory_enumerations"],
            "locks": times,
        }
        path.write_text(json.dumps(stats), encoding="utf-8")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
