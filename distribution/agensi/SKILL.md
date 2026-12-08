---
name: statelore-resume-review
description: Review an agent handoff against current evidence before resuming consequential work. Does not install hooks or require StateLore.
---

# StateLore Resume Review

Use when taking over a task, changing agent sessions, or returning after an interruption. This is a checklist, not a runtime or permission gate.

Read the current request, the handoff the user has authorized you to use, and current project evidence already available. Separate **still applicable**, **needs checking**, and **superseded or blocked**. Do not import approvals. If an old action may already have happened, inspect its independent receipt before proposing a retry. If evidence is unavailable, say what single check could resolve the gap. If two replacements disagree, show both rather than choosing the newest automatically.

Return a short list: current goal, constraints unchanged, evidence still applicable, unresolved blocker, and one proposed next check. Do not run that check from this skill if it needs new authorization. If no blocker appears, label this "context found", not "safe to execute".
