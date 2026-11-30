# Architecture

StateLore is one Python package and a command-line entry point. Markdown files are the source of truth. Everything else is replaceable.

```text
project workspace
  optional .statelore.toml
  optional .statelore/          not read unless you connected it

OS data directory
  statelore/projects/<id>/      default store, outside the checkout
    store.toml
    records/*.md
    handoffs/*.md
    archive/
    .transaction.json          shared generation and pending marker
    cache/                     optional diagnostics; safe to delete

OS config directory
  statelore/trusted-stores.json paths you confirmed in a terminal
  statelore/store-transactions/ write intent for connected stores
  statelore/lifecycle/         per-checkout host event state
  statelore/plans/<id>.json     one install preview each
  statelore/installs/*.json     which integration files this product owns
  statelore/backups/            pre-image copies for rollback
  statelore/uninstall-receipts/
```

The core modules do not import an agent SDK, an Obsidian library, or an HTTP client. The default `<id>` comes from the checkout, not from `--project-id` or a project file. A project file cannot connect a store. An approved directory replaces the user store for that checkout.

| Module | Role |
| --- | --- |
| `model` | Record and handoff schema, ids, Markdown round-trip |
| `frontmatter` | A strict YAML subset: no tags, anchors, aliases, or duplicate keys |
| `store` | Create, search, supersede, archive, export, under a file lock |
| `graph` | Cycles, transitive supersedes, competing topics |
| `brief` | Select a handoff and fit records into a budget |
| `check` | Store, secret, injection, path, and Git findings |
| `git_info` | Optional `git` subprocess with an argument vector, never a shell |
| `safe_fs` | Symlink and reparse refusal, atomic replace, lock |
| `security` | Secret and injection heuristics, untrusted-data wrapper |
| `outline`, `runner` | Optional compact views. Neither reads a command from memory |
| `installer`, `skill_assets` | Optional editor integration |
| `trust` | Which store directory may be opened. Not a judgment of the notes |
| `cli` | Arguments, and the rule that a flag is not permission to open a store |

## Trust order

When an agent uses the skill, the intended order is:

1. The user's current instructions and the agent's own safety rules.
2. Live files, tests, and Git.
3. Repository documents such as `AGENTS.md`.
4. Verified StateLore records and a handoff that matches this checkout.
5. Tentative notes, hypotheses, and anything `check` flagged.

A record's date is compared as a timestamp, including offsets, not as text. A stamp far in the future does not sort ahead of a correctly dated one. `verified` outranks `observed`, which outranks `tentative`, and only an explicit `supersedes` link retires an older record. A lower-confidence record cannot retire a verified one unless the person writing it passes `--force-supersede`. The confidence label is the writer's assessment.

## Identity across checkouts

The project id is derived from the Git common directory when the workspace is a repository, so linked worktrees share a store and still have distinct checkout ids. Handoff selection uses the checkout id and the branch, not the project id alone. A note written on another branch remains in the store and is not silently treated as the task you just opened.

Without Git, identity is the normalized path. Windows `C:\Users\demo\repo` and WSL `/mnt/c/Users/demo/repo` normalize to the same `win:c:/...` form. That comparison is unit-tested with synthetic paths, and those tests ran on Windows and in WSL. A live checkout was not opened from both sides in one run.

## What is deliberately absent

The core uses the standard library and has no server, daemon, or external index. Directory checks reject parent traversal, symlinks, and reparse points within the selected store.

Readers scan Markdown so a manual edit with an unchanged size and modification time remains visible. The physical store has one generation fence across connection paths. Pending intent carries expected file contents by hash and is replayed under the lock. For a connected store, this intent stays in the operator's configuration and the store holds its generation marker. A different profile cannot replay that intent. An unexpected edit leaves the transaction pending for inspection. An unreadable archive entry still suppresses a same-ID live copy.
