# Changelog

## Unreleased

- Explain a changed checkout for an explicitly resumed task without disclosing stale content; preserve the quiet CLI default.
- Handle closed output pipes without a traceback.
- Lead with a public PyPI demo and document Claude Code scope separately.

## 0.3.0

- Use one structured recovery request in the portable skill. An explicit empty result is a stop signal, not a reason to run more StateLore commands.
- Qualify named planned pauses on Click and Task in Codex CLI and OpenCode, with matched no-skill and changed-worktree controls.

## 0.3.0rc9 (GitHub preview)

- Preserve matching repository-owned portable skill files on CRLF checkouts without changing exact-byte preview and managed-file safeguards.
- Publish the scoped WSL Codex CLI preview with release documentation dogfooding evidence.

## 0.3.0rc8 (private pilot)

- Describe natural-language planned pauses and fresh continuations in one on-demand skill without scheduling or ordinary-turn hooks.
- Preserve repository-owned files already identical to the portable skill, including on uninstall and rollback.
- Add a native, end-to-end qualification gate and document the product decision.

## 0.3.0rc7 (private pilot)

- Add a portable project Agent Skill target without editor settings, instruction-file changes, or hooks.
- Preserve existing install ownership by requiring explicit uninstall before switching layouts.
- Refuse writes when an explicitly relocated store or config points inside the checkout, rather than silently saving to a fallback user store.
- Document the portable terminal workflow separately from native agent activation.

## 0.3.0rc6 (private pilot)

- Clarify the supported standalone workflow and the unqualified automatic integration.
- Add a reproducible installation and recovery smoke test and a bilingual quickstart.
- The CLI and quiet-mode runtime behavior are unchanged from RC5.

## 0.3.0rc5 (candidate)

- Record a bounded digest when handing off uncommitted text work. Recover only if observed files, staged state, and named artifacts still agree.
- Fast reject stale or unsealed dirty handoffs before scanning the knowledge store. No new hooks, daemon or automatic writes on resume.

## 0.3.0rc4 (candidate)

- Add an opt-in quiet setup. Do not schedule StateLore on normal turns; recover a named task on demand.
- Suppress automatic output on interrupted, ambiguous, or unverifiable recovery, without changing manual brief access.
- Recheck Git and lifecycle state before returning a bounded historical packet; never grant permission or execute a stored step.

## 0.3.0rc3 — candidate

- Search uses the same branch applicability as brief. Independent replacements remain visible as a conflict; one converged replacement is not a conflict.
- Git inspection explicitly includes untracked files even if local preferences hide them.
- `resume-check` reports a bounded continuation receipt without returning remembered commands or authorizing action.
- Canonical Markdown remains unchanged; no migration is required for these changes.

## 0.3.0rc2

- Recover a task's current linked records, including effective replacements and connected conflicts. Combine recovery and targeted recall with `brief --task ... --query ...`.
- Fit complete handoff and knowledge blocks within serialized budgets. Keep blocked status attached to handoff details and report omissions.
- Reconcile archive identities consistently across readers, mutations and export. Withhold affected live knowledge when an unreadable archive obscures retirement history.
- Preserve branch scope for `handoff --no-git` and report unknown commit applicability separately from missing commits.
- Distinguish normal stops, confirmed interruptions, unknown outcomes and saved task checkpoints. Report host configuration hints separately from PATH launchers.

## 0.3.0rc1 — 2026-11-30

- Compile smaller recovery briefs around the current handoff and its record IDs. Preserve conflict and omission signals within the text and JSON budgets.
- Recover interrupted Markdown writes and check read generations. Keep superseded predecessors retired when a replacement is archived or removed.
- Revalidate store connections against the approved directory identity. Reconfirm a connection made by an older version before using that directory.
- Use one lexical scorer for brief and search. Preserve strict Markdown reconciliation and skip unnecessary index rebuilds.
- Issue short lifecycle reminders, distinguish note and handoff receipts, and remove automatic follow-up turns. Bound command capture and withhold recognized credential output.
- Explain how a matching handoff can supply details for a low-risk edit authorized by the current user. Continue to require independent evidence for consequential claims.

## 0.2.0 — 2026-11-29

User setup can install documented lifecycle hooks for Codex, Cursor, Claude Code, and Antigravity. A session start sends a short reminder to run `statelore brief`. The notes stay in that command's output and are not copied into system or developer instructions. Later work in the same conversation can request another checkpoint, up to three times. A cancelled turn is not resumed. One session's save does not clear another session's unfinished work. A note is not treated as a finished task. Session end records only that substantial work ended without a save. An empty project adds no context. `statelore lifecycle disable` removes the hook commands with an atomic replace and keeps the notes. Antigravity receives the skill only. A new request in a session clears the earlier saved flag so later unfinished work can still be recorded. Codex session-end hooks use a 3 second timeout, which Codex 0.169.0 accepts. The hook command accepts its integration id so the installed command can start.

A no-query brief keeps one current decision, one negative result, and one error when newer unrelated notes would otherwise fill the cap. Search can find a record by its id. An identical note or an identical open handoff is not written again.

Project files no longer select a store, a project id, or an older data directory. `.statelore.toml` can only lower the brief budget.

These hooks are covered by handler tests and by the installer. A live model session inside Codex, Cursor, Claude Code, or Antigravity was not run for this revision. The skill remains the fallback.

## 0.1.4 — 2026-11-29

Search uses the same withhold rule as brief. A withheld search hit shows the id, status, kind, store origin, and rule names, not the title or body. `statelore get` still shows the record. Stored files are unchanged.

Text briefs from an approved store mark each shown note and handoff with `origin=approved`. User-store lines stay as they were. JSON briefs, search, and get include the selected store origin. Origin names the directory in use. It does not grade the notes.

A synthetic context-size comparison is in `docs/benchmarks/context-size.md`. At 82 stored records, rereading the notes was 15,475 `o200k_base` tokens and the brief that still held the planted decision was 213. A manual handoff of those facts was 53 tokens, and the skill text was 1,069. That is a tokenizer count, not a live model bill.

`uv tool install statelore` is documented next to pipx.

## 0.1.3 — 2026-11-29

Timestamps that affect which note or handoff is selected are compared as instants, including offsets and older ISO forms. A stamp far ahead of the clock no longer sorts first. `statelore check` reports `future_timestamp` and does not rewrite the file.

Routine examples and generated instructions use `observed`. `verified` remains the writer's assessment of inspectable evidence. Marking a note `verified` by mistake can block a later lower-confidence correction.

Briefs say whether the selected store is `user` or `approved`. An approved directory replaces the user store for that checkout. The notes are not merged, and their confidence is not changed. `statelore store disconnect` forgets the approval and deletes nothing. `--project-id` cannot open another project's memory. A write to an unauthorized `--store` is refused instead of being redirected.

Rendered briefs, search results, and `get` output neutralize boundary-marker lookalikes, including compatibility forms and invisible characters, without rewriting ordinary text. A record or handoff that matches a narrow injection or marker-spoofing check is omitted from the automatic brief and named by id. `statelore get` and `statelore search` still return it. Stored files, confidence, and exports are unchanged. This is defense in depth, not a guarantee against prompt injection.

The package build requires setuptools 77 or newer so the SPDX license expression is accepted. The development classifier is Alpha.

Upgrade with `pipx upgrade statelore`. Existing user notes stay in place. Preview install again after the upgrade.

## 0.1.2 — 2026-11-29

Security fix: a cloned repository could put a project directory or a store path from project configuration into the agent brief automatically, and the store's own project id was accepted. StateLore uses the user store outside the checkout. Project memory is not read, changed, or imported unless you confirm `statelore store allow` in a terminal. That confirmation allows the directory to be opened. It does not make the notes trusted. `--store` and `init` are not that confirmation.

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
