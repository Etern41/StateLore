# StateLore Command Reference

All commands accept `--workspace <dir>`, `--store <dir>`, `--project-id <slug>`, and `--format text|json` (where supported).

## Core Continuity Commands

- `statelore init [--local]` — Initialize a project memory store (`--local` stores under `.statelore/` in the workspace; default uses OS-standard user data directory).
- `statelore brief [--task <slug>] [--query <text>] [--max-chars 6000] [--max-records 12]` — Assemble a bounded context brief with Git/non-Git freshness, conflict detection, and handoff resolution. `--format json` uses the same character budget as text. A project config file can lower that budget, not raise it.
- `statelore note --kind <fact|decision|hypothesis|negative_result|error|historical> --title <text> [--confidence verified|observed|tentative] [--topic <slug>] [--body <text>] [--evidence <item>] [--path <relpath>] [--tag <tag>] [--supersedes <id>] [--conflicts-with <id>]` — Save a structured knowledge record.
- `statelore handoff --task <slug> --summary <text> --next-step <text> [--status open|blocked|completed] [--achieved <item>] [--evidence <item>] [--open-work <item>] [--risk <item>] [--path <relpath>]` — Save a work continuity checkpoint.
- `statelore search [query] [--kind <kind>] [--topic <slug>] [--tag <tag>] [--include-superseded] [--include-archived] [--limit 20]` — Targeted retrieval without loading the full store.
- `statelore get <id>` — Inspect the full Markdown record or handoff by ID.
- `statelore check` — Audit schema integrity, supersedes cycles, structural conflicts, stale paths/Git provenance, symlink hygiene, secrets, and advisory prompt-injection indicators.
- `statelore archive <id> [--reason <text>]` / `statelore retract <id> --reason <text>` — Move an obsolete or disproven item to `archive/`.
- `statelore delete <id> --yes` — Permanently delete a single owner-selected record or handoff.
- `statelore export --output <path> [--export-format json|markdown-dir]` — Export all records and handoffs cleanly.

## Optional Efficiency Commands

- `statelore outline <file> [--max-items 120]` — Print structural outline (classes, functions, traits, headings) with line numbers.
- `statelore run [--timeout 300] [--max-lines 40] -- <command> [args...]` — Execute a non-interactive check directly (no shell), persist full output to cache logs, and emit a compact summary.

## Setup and Diagnostics

- `statelore detect` — Read-only detection of OS, Git, and supported local agent integrations.
- `statelore install [--scope project|user] [--targets auto|codex,cursor,claude,antigravity,generic] [--dry-run] [--yes]` — Preview and install managed StateLore skill/adapter blocks with backups and SHA-256 manifest. `--yes` refuses if a selected file changed after that preview.
- `statelore uninstall [--scope project|user] [--yes]` — Remove managed StateLore integration files/blocks while preserving user edits and all memory data.
- `statelore rollback [--scope project|user] [--yes]` — Restore pre-install backups for undrifted managed files.
- `statelore doctor` — Check environment, installation manifest integrity, skill validity, and store health.
