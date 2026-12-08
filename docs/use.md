# Use

Run commands from the project directory, or pass `--workspace`. Add `--format json` when another program will read the result.

A supported lifecycle hook can remind the agent to recover a brief. The skill calls the CLI to save important findings and unfinished work during the same turn. Closing a session preserves only checkpoints already written.

A normal `Stop` records the end of a turn. A saved note records knowledge, while a handoff records the state of a task and can mark it completed. The brief flags a confirmed interruption without a saved handoff as `interrupted`. When a terminal event is missing or its outcome is ambiguous, it reports `unknown` and asks the agent to check the workspace. Handoff scope and knowledge trust still apply.

## Records

```bash
statelore note \
  --kind decision \
  --confidence observed \
  --topic auth \
  --title "Session cookies stay server-side" \
  --evidence "Checked the login handler" \
  --path "src/auth.py" \
  --body "The browser never stores the session token."
```

Kinds: `fact`, `decision`, `hypothesis`, `negative_result`, `error`, `historical`.

Confidence, from stronger to weaker: `verified`, `observed`, `tentative`. The default is `observed`. It is the writer's assessment, not an independent check. Use `verified` only when the claim cites a check someone can run again or a source someone can open. A mistaken `verified` label blocks a later correction at lower confidence unless `--force-supersede` is passed.

Status values are `active`, `superseded`, `disputed`, `retracted`, and `archived`. You normally change them through `--supersedes`, `archive`, or `retract` rather than by editing the frontmatter by hand. Hand-edited files are still loaded. `statelore check` reports files that do not match the schema, and one bad file does not hide the others.

A new record does not supersede an older one because it is newer. Pass `--supersedes <id>` to say so. If the target is `verified` and the new record is not, the write is refused unless you pass `--force-supersede`. After a forced override, `check` warns. It does not fail forever.

Two active `fact`, `decision`, or `hypothesis` records with the same topic and scope, and no supersedes link, are a competing pair. `check` warns. Recency is not a tie-break.

`--conflicts-with <id>` records an explicit disagreement between active records. A supersedes cycle is an error and is not resolved by guessing. A supersedes link whose target is missing is a warning unless that target has been archived.

`--body-file` must be a regular file inside the project, not a symlink, and at most 200000 bytes.

Secrets with a high-confidence shape (private keys, common token prefixes, password assignments, and similar) are refused. `--allow-sensitive` stores them anyway. Use that only for a synthetic example you intend to keep.

## Handoffs

```bash
statelore handoff \
  --task write-guide \
  --summary "Outlined the storage section" \
  --achieved "Decision record saved" \
  --evidence "statelore check passed" \
  --open-work "Examples are still missing" \
  --risk "Branch was rebased this morning" \
  --next-step "Add the synthetic example"
```

Status defaults to `open`. Other values: `blocked`, `completed`, `superseded`, `archived`.

A new open or blocked handoff supersedes older open or blocked handoffs for the same task, checkout, and branch. It does not close a different task, even in the same directory.

`statelore brief` then chooses as follows:

- One matching open or blocked handoff for this checkout and branch is selected.
- More than one task in this checkout and branch yields `ambiguous`. Pass `--task`.
- A task that exists only on another branch or checkout is `other_scope_only`. It is not selected for you.
- If Git can see that the recorded commit is not an ancestor of `HEAD`, or the commit is gone, the handoff is `stale`. `ahead` means this checkout has moved forward but the recorded commit is still an ancestor. `exact` means the commit matches. A directory without Git is `non_git`. A missing `git` binary is `git_unavailable`.

Recorded commit ids are accepted only when they are 7 to 64 hexadecimal characters. Anything else is not passed to Git.

## Brief, search, and maintenance

```bash
statelore brief
statelore brief --task write-guide --query auth --max-chars 4000 --max-records 8
statelore search "session"
statelore get rec-20261129-120000-0123abcd
statelore check
statelore archive <id>
statelore retract <id> --reason "The handler no longer does this"
statelore delete <id> --yes
statelore export --output ./memory-export --export-format markdown-dir
```

The default brief budget is 6000 characters and 12 records for both text and JSON. The untrusted-data wrapper around text is extra. Output is truncated to the budget and the result says so. Referenced relative paths that are missing become warnings. Absolute paths and `..` segments are not treated as workspace files.

Search requires all normalized query terms and ranks matches using identifier, lexical and confidence signals. `brief --query` accepts partial matches too. Search lists up to 100 matches and returns up to 12,000 output characters. It reports results omitted by the output budget. `get` explicitly reads a single historical item from a bounded Markdown file.

The brief budget counts rendered Unicode characters, including JSON formatting and the final newline. Its minimum is 500 and its default is 6000. An incomplete brief can include counters, conflict flags and handoff status without their full details. Narrow the task or query when you need more evidence.

`export` writes JSON or a directory of Markdown. JSON replaces a regular file at the path you give. A Markdown directory export refuses a destination that already exists and is not empty. A symlink at the destination is refused.

`--no-git` on `note` omits the current commit and branch. On `handoff`, it omits the revision and working tree provenance. The branch still isolates the task. A handoff with unknown revision applicability reports `no_recorded_sha`. Older handoffs saved without branch scope in a Git checkout can be inspected with `get <id>` and saved again after verifying the intended branch.

`brief --task <slug> --query <terms>` keeps the matching task's links alongside targeted recall. Applicable replacements can carry the task into a newer revision of its knowledge. Conflict groups and related topics and paths are evaluated on each fresh snapshot. `related_unavailable` counts invalid or withheld links. `related_omitted` counts available linked records excluded by output limits. A branch record can override a project record within its branch while preserving the original for other branches.

## Continuation receipt

```console
statelore --format json resume-check --task write-guide
```

| Status | Meaning |
| --- | --- |
| `context_found` | One open handoff matches the workspace, with no blocker in this bounded check. |
| `review_required` | Check the listed cause before relying on prior evidence: changes, unknown state, an applicable conflict, or incomplete evidence. |
| `not_ready` | The store or selection is incomplete, blocked, ambiguous, stale, withheld, or out of scope. |
| `no_context` | There is no open matching handoff. This does not start or reopen work. |

Read the JSON status, not the process exit code. Exit 0 means the check returned a receipt. The receipt contains no remembered next-step text and never approves work. It checks observed state, not whether old tests still pass, whether a human changed their mind outside this record, or whether an external action already happened. Use the live artifact or an independent receipt for those questions. Search and brief both use the current branch; use `get` with an explicit ID for historical inspection.

## Outline and run

```bash
statelore outline src/app.py
statelore run --timeout 30 --max-lines 40 -- pytest -q
```

`outline` prints a compact structural sketch for Python, Rust, Go, JavaScript/TypeScript, and Markdown headings. With a project root, a relative path must stay inside that root. Symlinks are rejected. Files over 2 MiB, or files that look binary, are rejected.

`run` executes the supplied argument vector without a shell. It caps capture at 2,000,000 bytes and writes a uniquely named cache log without command arguments. Output is withheld when a known credential pattern matches. A timeout exits 124 and preserves available output. POSIX timeout handling terminates the process group. Windows timeout handling terminates the parent process and can leave detached descendants running.

## Project file

Optional `.statelore.toml` in the project root can only lower the brief budget:

```toml
default_budget_chars = 4000
```

The file must be a regular file of at most 64 KiB. A symlink is refused. `default_budget_chars` must be from 500 to 100000 and can only lower the brief budget. The effective cap stays at 6000 unless you pass `--max-chars`. `store_path` and `project_id` in this file do not select a store. A directory inside the project is not opened unless you run `statelore store allow` in a terminal and confirm that path. That approval replaces the user store for this checkout; the notes are not merged, and their confidence is unchanged. `statelore store disconnect` returns to the user store and deletes nothing. `--store` does not grant permission, and a write to an unauthorized `--store` is refused instead of being sent to another directory. `--project-id` does not open another project's memory. A terminal yes stops a noninteractive approval. It does not prove a person is present if a process already controls that terminal. `STATELORE_HOME`, `STATELORE_STORE`, and `STATELORE_CONFIG_DIR` outside the checkout are operator configuration. Inside the checkout they are ignored. StateLore is not a sandbox for an agent that already has your files or shell.
