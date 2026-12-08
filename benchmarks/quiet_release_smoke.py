"""Exercise the documented private pilot against an installed CLI, with no agent."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def require(condition: object, message: object = "Release smoke failed") -> None:
    if not condition:
        raise AssertionError(message)


def main(executable: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="statelore-quiet-smoke-") as directory:
        root = Path(directory).resolve()
        home, repo = root / "home", root / "repo"
        home.mkdir()
        repo.mkdir()
        env = {key: value for key, value in os.environ.items() if not key.startswith(("STATELORE_", "GIT_", "CODEX_"))}
        env.update({
            "HOME": str(home), "USERPROFILE": str(home),
            "STATELORE_HOME": str(root / "state"), "PYTHONUTF8": "1",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        })
        user_instructions = home / ".codex" / "AGENTS.md"
        user_instructions.parent.mkdir()
        original = b"# Existing user instruction\n"
        user_instructions.write_bytes(original)

        def run(*args: str) -> str:
            result = subprocess.run(args, cwd=repo, env=env, capture_output=True, encoding="utf-8", timeout=30, check=False)
            if result.returncode:
                raise RuntimeError(f"{args[1:]} exited {result.returncode}: {result.stderr.strip()}")
            return result.stdout.strip()

        def sl(*args: str) -> str:
            return run(str(executable), *args)

        def js(*args: str):
            return json.loads(sl("--format", "json", *args))

        plan = js("setup", "--quiet")
        require(plan["changes"], plan)
        require(all(Path(change["path"]).is_relative_to(home) for change in plan["changes"]), plan)
        require(not any(change["kind"] == "hook_config" for change in plan["changes"]), plan)
        require(js("setup", "--yes", plan["plan_id"])["applied"] is True)
        require(not list(home.rglob("hooks.json")), "Quiet setup must not create lifecycle hooks")

        run("git", "init", "-q")
        local_instructions = repo / "AGENTS.md"
        local_instructions.write_bytes(original)
        portable = js("install", "--scope", "project", "--targets", "portable")
        skill_root = repo / ".agents" / "skills" / "statelore"
        require(len(portable["changes"]) == 3, portable)
        require(all(Path(change["path"]).is_relative_to(skill_root) for change in portable["changes"]), portable)
        require(not skill_root.exists())
        require(js("install", "--scope", "project", "--yes", portable["plan_id"])["applied"] is True)
        require((skill_root / "SKILL.md").is_file())
        require(local_instructions.read_bytes() == original)
        sl("rollback", "--scope", "project", "--yes")
        require(not (skill_root / "SKILL.md").exists())
        require(local_instructions.read_bytes() == original)
        run("git", "add", "AGENTS.md")
        work = repo / "working.txt"
        work.write_text("initial\n", encoding="utf-8")
        run("git", "add", "working.txt")
        run("git", "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid", "commit", "-qm", "Initial file")
        work.write_text("draft A\n", encoding="utf-8")
        status = run("git", "status", "--porcelain")
        for task, marker in (("invoice-import", "check-empty-csv"), ("pagination", "check-next-page")):
            sl("handoff", "--task", task, "--summary", "Parser drafted", "--next-step", marker, "--path", "working.txt")
        packet = js("resume-context", "--task", "invoice-import")
        require(packet["matched_handoff"]["next_step"] == "check-empty-csv", packet)
        require(packet["grants_authorization"] is False)
        require("check-next-page" not in json.dumps(packet))
        require(sl("resume-context", "--task", "missing-task") == "")
        require(js("resume-context", "--task", "missing-task") == {})
        work.write_text("draft B\n", encoding="utf-8")
        require(run("git", "status", "--porcelain") == status)
        require(js("resume-context", "--task", "invoice-import") == {})
        require(js("resume-check", "--task", "invoice-import")["status"] == "review_required")
        sl("rollback", "--scope", "user", "--yes")
        require(user_instructions.read_bytes() == original)
        require(not list(home.rglob("SKILL.md")))
        require(js("brief", "--task", "invoice-import")["matched_handoff"]["task"] == "invoice-import")
        print("PASS: installed quiet setup, task isolation, stale abstention, rollback, and retained Markdown.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: quiet_release_smoke.py /absolute/path/to/installed/statelore")
    main(Path(sys.argv[1]).resolve(strict=True))
