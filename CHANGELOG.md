# Changelog

## 0.1.0 — 2026-11-29

First public release.

- Local Markdown memory for facts, decisions, hypotheses, negative results, errors, and historical notes.
- Handoffs with a task, a checkout, and a branch. Parallel tasks stay ambiguous.
- Bounded `brief` in text and JSON. `get` and `search` use the same untrusted-data framing.
- `statelore setup` detects known agent directories and installs one skill after `--yes`.
- Install, reinstall, uninstall, and rollback refuse to overwrite edits made after the plan. A partial rollback keeps its journal.
- Linked worktrees share a store. A command started in a subdirectory uses the project root.
- No runtime dependencies, no network calls, and no model calls.
