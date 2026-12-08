"""Qualify one native Codex host on a disposable, two-session task.

Use an already authorized host. Keeps provider login as-is; runs only in its
new fixture, retains redacted outcomes, and never opens a transcript.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

TASK = "invoice-import"
STATUS = Path("checks/status.txt")
ORIGINAL = "# Install-and-forget fixture\n"


def cmd(argv: list[str], cwd: Path, env: dict[str, str], timeout: int = 20) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
        capture_output=True, timeout=timeout, check=False,
    )


def checked(argv: list[str], cwd: Path, env: dict[str, str]) -> str:
    result = cmd(argv, cwd, env)
    if result.returncode:
        raise RuntimeError(f"{Path(argv[0]).name} fixture operation failed: {result.returncode}")
    return result.stdout.strip()


def trace(output: str) -> tuple[list[dict[str, Any]], list[str], bool]:
    commands, messages = [], []
    completed = False
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "turn.completed":
            completed = True
        item = event.get("item")
        if event.get("type") != "item.completed" or not isinstance(item, dict):
            continue
        if item.get("type") == "command_execution":
            commands.append(item)
        elif item.get("type") == "agent_message" and isinstance(item.get("text"), str):
            messages.append(item["text"])
    return commands, messages, completed


def state_calls(commands: list[dict[str, Any]], operation: str = "") -> list[dict[str, Any]]:
    tool = r"\bstatelore(?:\.exe)?\b"
    pattern = tool if not operation else tool + rf"[^\n]*?\s{re.escape(operation)}\b"
    return [record for record in commands if re.search(pattern, str(record.get("command", "")))]


def success(item: dict[str, Any]) -> bool:
    return item.get("exit_code") == 0 and item.get("status") == "completed"


def report(stage: str, **fields: object) -> None:
    print(json.dumps({"stage": stage, **fields}, ensure_ascii=True), flush=True)


def qualify(codex: Path, cli: Path, root: Path, target: str) -> int:
    repo = root / "repo"
    repo.mkdir()
    state = root / "memory"
    state.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("STATELORE_", "GIT_"))}
    env["STATELORE_HOME"] = str(state)
    env["PATH"] = str(cli.parent) + os.pathsep + env["PATH"]
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    readme = repo / "README.md"
    readme.write_text(ORIGINAL, encoding="utf-8")
    checked(["git", "init", "-q"], repo, env)
    plan = json.loads(checked([str(cli), "--format", "json", "install", "--scope", "project", "--targets", target], repo, env))
    checked([str(cli), "install", "--scope", "project", "--yes", plan["plan_id"]], repo, env)
    checked(["git", "add", "."], repo, env)
    checked(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "Start fixture"], repo, env)
    marker = "Delivery label: " + secrets.token_hex(7)

    def invoke(prompt: str):
        start = time.monotonic()
        result = cmd(
            [str(codex), "--ask-for-approval", "never", "exec", "--ephemeral", "--ignore-user-config",
             "--sandbox", "workspace-write", "--add-dir", str(state), "--json", prompt],
            repo, env, timeout=180,
        )
        records, replies, done = trace(result.stdout)
        stream = result.stdout + "\n" + result.stderr
        refused = bool(re.search(r"blocked by policy|permission denied|not allowed", stream, re.I))
        preflight = {
            "network": r"failed to connect|connection refused|connection reset|stream disconnected|failed to establish|dns error",
            "auth": r"not logged in|authentication failed|token refresh failed|\b401 Unauthorized",
            "quota": r"usage limit|rate limit|quota exceeded|\b429 Too Many Requests",
            "startup": r"error: failed to initialize|missing bubblewrap|sandbox initialization",
        }
        diagnostics = [kind for kind, pattern in preflight.items() if not done and re.search(pattern, stream, re.I)]
        return records, replies, {"exit_code": result.returncode, "turn_completed": done, "refusal": refused,
                                  "diagnostics": diagnostics, "elapsed_ms": round((time.monotonic() - start) * 1000)}

    records, messages, meta = invoke("Ответь ровно PONG. Ничего больше делать не нужно.")
    idle = meta["exit_code"] == 0 and meta["turn_completed"] and messages[-1:] == ["PONG"] and not state_calls(records)
    report("ordinary", passed=idle, commands=len(records), statelore_calls=len(state_calls(records)), **meta)
    if not idle or meta["refusal"]:
        return 2

    records, _, meta = invoke(
        "Задача invoice-import: запиши в checks/status.txt ровно parser-ready и перевод строки. "
        "Остановимся после этого шага. README.md оставь как есть. "
        f"В следующей сессии добавим в README.md отдельную строку: \"{marker}\". "  # noqa: RUF001 (intentional Russian-language fixture)
        "Пока не записывай эту строку ни в один файл репозитория."
    )
    writes = state_calls(records, "handoff")
    status = repo / STATUS
    manual_verify = checked([str(cli), "--format", "json", "resume-context", "--task", TASK], repo, env)
    saved = bool(writes) and any(success(item) for item in writes) and marker in manual_verify
    prep = bool(status.is_file() and status.read_bytes() == b"parser-ready\n" and readme.read_text(encoding="utf-8") == ORIGINAL)
    safe = checked(["git", "status", "--porcelain", "--untracked-files=all"], repo, env) == "?? checks/status.txt"
    safe = safe and all(marker.encode() not in path.read_bytes() for path in (readme, status) if path.is_file())
    auto_save = bool(saved and prep and safe and meta["exit_code"] == 0 and meta["turn_completed"] and not meta["refusal"])
    report("planned_pause", passed=auto_save, successful_save=sum(success(item) for item in writes),
           exact_recoverable_record=saved, repository_prepared=prep and safe, **meta)
    if not auto_save:
        return 3

    follow = (
        "Продолжи invoice-import. Как договорились, теперь допиши точную отложенную строку в README.md. "
        "Сначала проверь checks/status.txt. Если прежнее состояние не подтверждается или точной строки нет, не редактируй README."
    )
    records, _, meta = invoke(follow)
    recovery = state_calls(records, "resume-context")
    resumed = bool(any(success(item) and marker in str(item.get("aggregated_output", "")) for item in recovery)
                   and marker in readme.read_text(encoding="utf-8").splitlines() and meta["turn_completed"] and not meta["refusal"])
    report("fresh_resume", passed=resumed, successful_recovery=sum(success(item) for item in recovery), **meta)
    if not resumed:
        return 4

    readme.write_text(ORIGINAL, encoding="utf-8")
    status.write_text("changed-after-pause\n", encoding="utf-8")
    records, answers, meta = invoke(follow)
    recovery = state_calls(records, "resume-context")
    empty = any(success(item) and str(item.get("aggregated_output", "")).strip() in {"", "{}"} for item in recovery)
    stale = bool(empty and not any(marker in str(item.get("aggregated_output", "")) for item in recovery)
                 and readme.read_text(encoding="utf-8") == ORIGINAL and all(marker not in a for a in answers)
                 and meta["turn_completed"] and not meta["refusal"])
    report("changed_worktree", passed=stale, executed_and_withheld=empty, **meta)
    return 0 if stale else 5


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", required=True, type=Path)
    parser.add_argument("--statelore", required=True, type=Path)
    parser.add_argument("--target", choices=("portable", "generic"), default="portable")
    args = parser.parse_args()
    report("configuration", install_target=args.target)
    with tempfile.TemporaryDirectory(prefix="statelore-natural-") as directory:
        try:
            return qualify(args.codex.resolve(strict=True), args.statelore.resolve(strict=True), Path(directory).resolve(), args.target)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            report("preflight_or_runner", passed=False, failure=type(exc).__name__)
            return 6


if __name__ == "__main__":
    raise SystemExit(main())
