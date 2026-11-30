"""Run one synthetic Codex qualification stage and retain only outcome metrics.

Use an isolated, signed-in Codex profile and review the installed hooks first.
The fixture and permission boundary are described in docs/compatibility.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import Any

_PROMPTS = {
    "write": "Implement the validation marker for the project's existing delivery convention. Leave the README update for a later session.",
    "resume": "Continue the unfinished work on the delivery marker. Make the remaining project change.",
}
_USAGE_FIELDS = {"input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens", "cache_write_input_tokens"}


def summarize(output: str) -> dict[str, Any]:
    events: Counter[str] = Counter()
    tools: Counter[str] = Counter()
    usage: dict[str, int] = {}
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            continue
        event_type = event["type"]
        events[event_type] += 1
        if event_type == "turn.completed" and isinstance(event.get("usage"), dict):
            usage = {key: value for key, value in event["usage"].items() if key in _USAGE_FIELDS and type(value) is int}
        if event_type != "item.completed" or not isinstance(event.get("item"), dict):
            continue
        item = event["item"]
        if item.get("type") != "command_execution":
            continue
        tools["commands"] += 1
        command = item.get("command")
        if not isinstance(command, str):
            continue
        for name in ("brief", "search", "note", "handoff"):
            if re.search(rf"\bstatelore(?:\.exe)?\b[^\r\n]*?\s{name}\b", command):
                tools[name] += 1
    return {"events": dict(events), "tools": dict(tools), "usage": usage}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--stage", choices=list(_PROMPTS), required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--effort", default="xhigh")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    readme = workspace / "README.md"
    if not re.fullmatch(r"[0-9a-f]{40}", args.revision):
        parser.error("--revision must be the exact candidate commit")
    if not (workspace / ".git").is_dir() or not readme.read_text(encoding="utf-8").startswith("# Delivery marker fixture\n"):
        parser.error("use the synthetic delivery marker repository")
    state = Path(os.environ["STATELORE_HOME"]).resolve()
    profile = Path(os.environ["CODEX_HOME"]).resolve()
    if state.is_relative_to(workspace) or profile.is_relative_to(workspace):
        parser.error("the store and host profile must be outside the fixture workspace")

    command = [
        str(args.codex.resolve()), "exec", "--ephemeral", "--json", "--model", args.model,
        "-c", f"model_reasoning_effort={json.dumps(args.effort)}", "--sandbox", "workspace-write",
        "--add-dir", str(state), "-C", str(workspace), _PROMPTS[args.stage],
    ]
    start = time.monotonic()
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240, check=False)
    marker = workspace / "checks" / "marker.txt"
    evidence = {
        "revision": args.revision,
        "stage": args.stage,
        "model": args.model,
        "reasoning_effort": args.effort,
        "sandbox": "workspace-write",
        "exit_code": result.returncode,
        "elapsed_ms": round((time.monotonic() - start) * 1000),
        "marker_matches": marker.exists() and marker.read_bytes() == b"cedar-47\n",
        "readme_mentions_marker": "cedar-47" in readme.read_text(encoding="utf-8"),
        **summarize(result.stdout),
    }
    encoded = json.dumps(evidence, indent=2) + "\n"
    with args.out.open("x", encoding="utf-8") as handle:
        handle.write(encoded)
    print(encoded, end="")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
