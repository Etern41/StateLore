"""Optional bounded non-interactive command runner (`statelore run`).

Executes an explicit argv list (never via ``shell=True`` and never sourced from
memory records), saves the full output to a local cache log file, and emits a
compact digest emphasizing failures, warnings, and head/tail lines.
"""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from statelore.errors import UsageError
from statelore.paths import get_cache_dir, slugify
from statelore.safe_fs import atomic_write_text
from statelore.security import neutralize_boundary_markers

_HIGHLIGHT_RE = re.compile(
    r"(?i)\b(?:error|failed|failure|traceback|panic|exception|fatal|assert(?:ion)?error)\b"
)


@dataclass(frozen=True)
class RunResult:
    """Result of executing a bounded non-interactive command."""

    command: list[str]
    cwd: str
    exit_code: int
    timed_out: bool
    elapsed_ms: int
    total_lines: int
    total_chars: int
    log_path: str
    digest_lines: list[str]


def run_bounded_command(
    argv: list[str],
    *,
    cwd: Path,
    log_dir: Path | None = None,
    timeout_seconds: float = 300.0,
    max_lines: int = 40,
    max_chars: int = 4000,
) -> RunResult:
    """Execute ``argv`` directly (no shell), persist full output, and return a compact digest."""
    if not argv or not argv[0].strip():
        raise UsageError("No command provided to `statelore run`. Usage: statelore run -- <cmd> [args...]")
    if timeout_seconds <= 0:
        raise UsageError("Timeout must be a positive number of seconds.")

    resolved_cwd = cwd.resolve()
    target_log_dir = (log_dir if log_dir is not None else get_cache_dir() / "logs").resolve()
    target_log_dir.mkdir(parents=True, exist_ok=True)

    start = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.run(
            argv,
            cwd=str(resolved_cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
        )
        exit_code = proc.returncode
        output = proc.stdout or ""
        if len(output) > 2_000_000:
            output = output[:2_000_000] + "\n[statelore run] Output truncated to 2000000 characters.\n"
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        exit_code = 124
        output = exc.stdout if isinstance(exc.stdout, str) else ""
        output = output + f"\n[statelore run] Command timed out after {timeout_seconds:.1f}s.\n"
    except FileNotFoundError as exc:
        raise UsageError(f"Executable not found: {argv[0]!r}") from exc

    elapsed_ms = int((time.monotonic() - start) * 1000)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    cmd_slug = slugify(Path(argv[0]).name, fallback="cmd", max_len=24)
    log_file = target_log_dir / f"{stamp}-{cmd_slug}.log"
    header = (
        f"# command: {' '.join(argv)}\n"
        f"# cwd: {resolved_cwd}\n"
        f"# exit_code: {exit_code}\n"
        f"# timed_out: {timed_out}\n"
        f"# elapsed_ms: {elapsed_ms}\n"
        "---\n"
    )
    atomic_write_text(target_log_dir, log_file, header + output)

    lines = output.splitlines()
    digest = _build_digest(lines, max_lines=max(6, max_lines), max_chars=max(400, max_chars))
    return RunResult(
        command=list(argv),
        cwd=str(resolved_cwd),
        exit_code=exit_code,
        timed_out=timed_out,
        elapsed_ms=elapsed_ms,
        total_lines=len(lines),
        total_chars=len(output),
        log_path=str(log_file),
        digest_lines=digest,
    )


def _build_digest(lines: list[str], *, max_lines: int, max_chars: int) -> list[str]:
    if not lines:
        return ["(no output)"]
    if len(lines) <= max_lines and sum(len(x) + 1 for x in lines) <= max_chars:
        return lines

    head_count = max(3, max_lines // 4)
    tail_count = max(4, max_lines // 2)
    head_idx = list(range(min(head_count, len(lines))))
    tail_start = max(len(head_idx), len(lines) - tail_count)
    tail_idx = list(range(tail_start, len(lines)))

    # Pick diagnostic/error lines from the middle section
    remaining_slots = max(0, max_lines - len(head_idx) - len(tail_idx))
    mid_idx: list[int] = []
    if remaining_slots > 0 and tail_start > len(head_idx):
        for i in range(len(head_idx), tail_start):
            if _HIGHLIGHT_RE.search(lines[i]):
                mid_idx.append(i)
                if len(mid_idx) >= remaining_slots:
                    break

    selected_indices = sorted(set(head_idx + mid_idx + tail_idx))
    result: list[str] = []
    used_chars = 0
    prev: int | None = None
    for idx in selected_indices:
        if prev is not None and idx > prev + 1:
            skipped = idx - prev - 1
            marker = f"... [{skipped} line(s) omitted] ..."
            result.append(marker)
            used_chars += len(marker) + 1
        line = lines[idx]
        if len(line) > 300:
            line = line[:297] + "..."
        if used_chars + len(line) + 1 > max_chars and result:
            result.append("... [digest truncated to char budget] ...")
            break
        result.append(line)
        used_chars += len(line) + 1
        prev = idx
    return result


def format_run_text(result: RunResult) -> str:
    """Format a ``RunResult`` concisely for terminal and agent consumption."""
    status = "TIMEOUT" if result.timed_out else ("OK" if result.exit_code == 0 else "FAILED")
    lines = [
        f"StateLore Run: {status} (exit={result.exit_code}, {result.elapsed_ms} ms)",
        f"  command: {' '.join(result.command)}",
        f"  output:  {result.total_lines} line(s), {result.total_chars} char(s)",
        f"  log:     {result.log_path}",
        "---",
        *[neutralize_boundary_markers(line) for line in result.digest_lines],
    ]
    return "\n".join(lines)
