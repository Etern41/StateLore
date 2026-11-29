# Project state

Status date: 29 November 2026. Version 0.2.0. The source is https://github.com/Etern41/StateLore. The last published release is 0.1.4 at `9c4de77546158ed00c42d84e9693eb650082889f`.

## Decisions

- The public name is StateLore. The package, command, and skill directory are `statelore`.
- The license is Apache-2.0.
- Markdown files are the source of truth. The cache index is derived. There is no second data directory and no older project filename.
- `.statelore.toml` can only lower the brief budget. It cannot choose a store or a project id.
- User setup may install documented lifecycle hooks. Project setup does not. A hook sends a reminder to run `statelore brief`. It does not copy notes into system or developer context. A stop follow-up can happen again after later work, at most three times, and does not resume a cancelled turn. A save belongs to one session.
- A no-query brief keeps one current decision, one negative result, and one error inside the record cap. Search can address a record by id. Identical notes and identical open handoffs are not stored twice.
- A newer note does not replace an older one. A lower confidence cannot override `verified` unless `--force-supersede` is passed.
- Parallel open handoffs in one checkout and branch are ambiguous.

## What this release does not claim

- Codex CLI 0.169.0 was qualified in an isolated profile: brief on a new session, a handoff on a later turn, and recovery of that handoff in a second session. Cursor, Claude Code, and Antigravity had no live session. Antigravity hooks are not installed. The owner's Codex profile was not modified.
- Tokenizer counts in `docs/benchmarks/context-size.md` are not a model bill.
- `verified` is the writer's claim, not a signature.
- A killed process does not preserve reasoning that was never written.

## Supply chain

Do not create a `v0.2.0` tag until the owner asks. That tag runs `.github/workflows/release.yml` and publishes through PyPI Trusted Publishing. Do not replace the 0.1.0–0.1.4 artifacts.
