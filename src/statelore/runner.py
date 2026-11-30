"""Bounded capture of an explicitly supplied non-interactive command."""

from __future__ import annotations

import math
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from statelore.errors import UsageError
from statelore.paths import get_cache_dir, slugify
from statelore.safe_fs import atomic_write_text
from statelore.security import neutralize_boundary_markers, scan_for_secrets

_MAX_OUTPUT_BYTES = 2_000_000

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
    output_truncated: bool = False


def run_bounded_command(
    argv: list[str],
    *,
    cwd: Path,
    log_dir: Path | None = None,
    timeout_seconds: float = 300.0,
    max_lines: int = 40,
    max_chars: int = 4000,
) -> RunResult:
    """Run an explicit command and retain a bounded prefix of its output."""
    if not argv or not argv[0].strip():
        raise UsageError("No command provided to `statelore run`. Usage: statelore run -- <cmd> [args...]")
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise UsageError("Timeout must be a positive number of seconds.")
    if any("\x00" in argument for argument in argv):
        raise UsageError("Command arguments cannot contain NUL.")

    resolved_cwd = cwd.resolve()
    target_log_dir = (log_dir if log_dir is not None else get_cache_dir() / "logs").resolve()
    target_log_dir.mkdir(parents=True, exist_ok=True)

    start = time.monotonic()
    try:
        proc = subprocess.Popen(
            argv,
            cwd=str(resolved_cwd),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=os.name == "posix",
        )
    except OSError as exc:
        raise UsageError(f"Cannot launch {Path(argv[0]).name!r}: {exc.strerror}") from exc

    buffered = bytearray()
    output_truncated = False
    guard = threading.Lock()

    def drain() -> None:
        nonlocal output_truncated
        if proc.stdout is None:
            return
        try:
            with proc.stdout as stream:
                while chunk := os.read(stream.fileno(), 65_536):
                    with guard:
                        space = _MAX_OUTPUT_BYTES - len(buffered)
                        buffered.extend(chunk[:space])
                        output_truncated |= len(chunk) > space
        except OSError:
            with guard:
                output_truncated = True

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    deadline = start + timeout_seconds
    try:
        exit_code = proc.wait(timeout=max(0, deadline - time.monotonic()))
        reader.join(timeout=max(0, deadline - time.monotonic()))
        timed_out = reader.is_alive()
    except subprocess.TimeoutExpired:
        timed_out = True
        exit_code = 124
    if timed_out:
        exit_code = 124
        with suppress(ProcessLookupError):
            if sys.platform != "win32":
                os.killpg(proc.pid, signal.SIGKILL)
            elif proc.poll() is None:
                proc.kill()
        with suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=0.25)
        reader.join(timeout=0.25)
    with guard:
        output = buffered.decode("utf-8", errors="replace").replace("\r\n", "\n")
        truncated = output_truncated or reader.is_alive()
    if scan_for_secrets(output):
        output = "[statelore run] Output withheld because it contains a possible credential.\n"
    if truncated:
        output += "\n[statelore run] Output capture is incomplete.\n"
    if timed_out:
        output += f"\n[statelore run] Command timed out after {timeout_seconds:.1f}s.\n"

    elapsed_ms = int((time.monotonic() - start) * 1000)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    cmd_slug = slugify(Path(argv[0]).name, fallback="cmd", max_len=24)
    log_file = target_log_dir / f"{stamp}-{cmd_slug}-{uuid.uuid4().hex[:12]}.log"
    header = (
        f"# executable: {cmd_slug}\n"
        f"# exit_code: {exit_code}\n"
        f"# timed_out: {timed_out}\n"
        f"# elapsed_ms: {elapsed_ms}\n"
        "---\n"
    )
    atomic_write_text(target_log_dir, log_file, header + output)

    lines = output.splitlines()
    digest = _build_digest(lines, max_lines=max(6, max_lines), max_chars=max(400, max_chars))
    return RunResult(
        command=[cmd_slug],
        cwd=str(resolved_cwd),
        exit_code=exit_code,
        timed_out=timed_out,
        elapsed_ms=elapsed_ms,
        total_lines=len(lines),
        total_chars=len(output),
        log_path=str(log_file),
        digest_lines=digest,
        output_truncated=truncated,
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
            if len(result) + 1 < max_lines and used_chars + len(marker) + 1 < max_chars:
                result.append(marker)
                used_chars += len(marker) + 1
        line = lines[idx]
        if len(line) > 300:
            line = line[:297] + "..."
        if len(result) >= max_lines or used_chars + len(line) + 1 > max_chars:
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
