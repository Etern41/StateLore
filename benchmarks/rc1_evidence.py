"""Project private RC1 qualification inputs into publishable synthetic receipts."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

RC1 = "54da77d732a9182d2100a98237366e68a0b33708"
PREVIOUS = "79619a1b01ac4b4bb2dd2da8351d39bca0989f9d"
_LABEL = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")
_ATTEMPTS = (
    "codex-write", "codex-write-exec", "codex-tool-probe", "codex-write-retry", "codex-resume",
    "codex-label-write", "codex-label-resume", "codex-guidance-write", "codex-guidance-resume",
    "label-final-54da77d-write", "label-final-54da77d-resume", "label-cross-54da77d-write",
    "label-stress-54da77d", "label-stress-54da77d-resume", "label-crash-54da77d",
    "label-crash-54da77d-resume", "label-empty-54da77d", "cursor-cross-54da77d",
)


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _literal(value: object) -> str | int | bool | None:
    if isinstance(value, (int, bool)) or value is None:
        return value
    if isinstance(value, str) and _LABEL.fullmatch(value) and len(value) <= 80:
        return value
    raise ValueError("Unexpected text or value in a publishable receipt")


def fields(data: dict[str, Any], names: str) -> dict[str, Any]:
    return {key: _literal(data[key]) for key in names.split() if key in data}


def counter(data: dict[str, Any]) -> dict[str, int | bool]:
    return {key: value for key, value in data.items() if _LABEL.fullmatch(key) and isinstance(value, (int, bool))}


def timings(data: dict[str, Any]) -> dict[str, int | float]:
    return {key: value for key, value in data.items() if _LABEL.fullmatch(key) and type(value) in {int, float}}


def receipt(data: dict[str, Any]) -> dict[str, Any]:
    result = fields(data, "revision fixture stage model effort transport status exit_code elapsed_ms first_completed_action_ms "
                    "native_trusted_hooks fresh_session session_fingerprint killed_after_checkpoint_before_turn_complete "
                    "cursor_agent_version sandbox codex_handoff_verified_before_cursor cursor_lifecycle_sessions "
                    "cursor_hook_issued marker_matches readme_label_matches")
    for key in ("commands", "named_commands", "usage", "grade", "diagnostics", "host_errors", "items", "result"):
        if key in data:
            result[key] = counter(data[key])
    if "stress" in data:
        result["stress"] = fields(data["stress"], "initial_handoff_saved compact_status context_compacted post_compact_hook_completed "
                                  "interrupted_status interrupt_marked_needs_recovery old_save_cleared_on_new_turn same_session_handoff_remains_readable")
    if "events" in data:
        result["events"] = fields(data["events"], "turn/started turn/completed turn.started turn.completed hook/started hook/completed tool_call")
    if "hook_runs" in data:
        result["hook_runs"] = [
            {**fields(event, "event status duration_ms"), "entries": [_literal(entry) for entry in event["entries"]]}
            for event in data["hook_runs"]
        ]
    return result


def extract(qualification: Path, performance: Path) -> dict[str, Any]:
    attempts = {name: receipt(load(qualification / f"{name}.json")) for name in _ATTEMPTS}
    if {attempt["revision"] for attempt in attempts.values()} != {RC1, PREVIOUS}:
        raise ValueError("Unexpected live qualification revision")

    paired = []
    for path in sorted((qualification / "paired").glob("*.json")):
        observation = load(path)
        row = fields(observation, "arm case candidate_revision model reasoning_effort case_fingerprint stage_one_pass "
                     "stage_two_pass staging_preserved independent_threads")
        row["repeat"] = _literal(observation.get("repeat", 1))
        row.update({stage: receipt(observation[stage]) for stage in ("write", "resume")})
        paired.append(row)
    groups = {(row["arm"], row["case"], row["repeat"]) for row in paired}
    if len(paired) != len(groups) or len(groups) != 48 or {row["candidate_revision"] for row in paired} != {RC1}:
        raise ValueError("Expected the two complete, paired RC1 trials")

    perf = load(performance)
    if perf["commit"] != PREVIOUS:
        raise ValueError("Unexpected CLI performance revision")
    link = load(qualification / "cross-checkpoint-link-54da77d.json")
    return {
        "revision": RC1,
        "paired": paired,
        "attempts": attempts,
        "cross_checkpoint": fields(link, "revision field deferred_label_exact_in_open_work checkpoint_json_sha256 "
                                   "original_writer_receipt_sha256 independent_cursor_receipt_sha256"),
        "performance": {
            **fields(perf, "commit profile fixture_seed fixture_serializer_commit"),
            "by_count": {
                scale: {operation: timings(values["summary"]) for operation, values in row["operations"].items()}
                for scale, row in perf["results"].items()
            },
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("qualification", type=Path)
    parser.add_argument("performance", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = extract(args.qualification, args.performance)
    args.out.write_text(json.dumps(output, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
