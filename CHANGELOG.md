# Changelog

## 0.1.2 — 2026-11-29

Security fix: a cloned repository could put its `.statelore/`, `.keeprelay/`, or `store_path` into the agent brief automatically, and the store's own `project_id` was accepted. StateLore now uses the user store outside the checkout. Project memory is not read, changed, or imported unless you confirm `statelore store allow` in a terminal. That confirmation allows the directory to be opened. It does not make the notes trusted. `--store` and `init` are not that confirmation.

Upgrade with `pipx upgrade statelore` (or `python -m pip install --upgrade statelore`). Notes already in the user store stay there. If you used a directory inside a project, run `statelore store allow` once in a terminal to keep using it. Nothing is copied or deleted for you. Then run `statelore setup` and apply the plan id it prints. A preview saved by 0.1.1 is not reused.

`setup` and `install` keep every preview. `--yes PLAN` applies that preview. `--yes` alone applies a plan only when one is waiting. On a terminal you can confirm the plan just shown.

## 0.1.1 — 2026-11-29

- Existing files and directories keep their permissions when StateLore writes. New private files are still created with a private mode.
- `setup` and `install` save the preview. `--yes` applies that saved plan and stops if a file changed after it was shown, or if the plan belongs to another StateLore version or install root.
- `setup` installs once for the user. Later projects use the same skill. `install --scope project` remains available.

## 0.1.0 — 2026-11-29

First public release.

- Local Markdown memory for facts, decisions, hypotheses, negative results, errors, and historical notes.
- Handoffs with a task, a checkout, and a branch. Parallel tasks stay ambiguous.
- Bounded `brief` in text and JSON. `get` and `search` use the same untrusted-data framing.
- `statelore setup` detects known agent directories and installs one skill after `--yes`.
- Install, reinstall, uninstall, and rollback refuse to overwrite edits made after the plan. A partial rollback keeps its journal.
- Linked worktrees share a store. A command started in a subdirectory uses the project root.
- No runtime dependencies, no network calls, and no model calls.
