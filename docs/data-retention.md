# Data retention

StateLore stores what you explicitly write. It does not import chat transcripts, shell history, or environment variables into the store.

## What is written

- One Markdown file per record or handoff, plus `store.toml`.
- A small transaction marker and temporary write intent for interrupted updates. Intent for a connected project store lives in private StateLore configuration.
- A bounded local cache log for each explicit `run` command. Command arguments are omitted.
- If you install integrations: a manifest, backups of replaced files, and an uninstall receipt. Those live in the config directory, not in the store.
- Git metadata on a record is the branch name and the commit id of the workspace at write time, unless you passed `--no-git`. It is not a copy of the repository.
- An unreadable or ambiguous archive can obscure which legacy entries were retired. StateLore withholds live entries of the affected type until the archive can be verified. Inspect and repair the source files before retrying. The files are kept for review.

Frontmatter is plain text. A person with the files can read them in an editor. Obsidian can open the directory too, if you want that. StateLore does not require it and does not sync a vault.

## What is not collected

No telemetry, no account, and no remote backup. Deleting the store on this machine deletes the only copy StateLore made, unless you exported one or your own backup tool copied it.

Reading a brief inside an agent can send that text to a model provider. That transfer is the agent's request, not a StateLore feature. Do not put secrets into notes if an agent will later read them.

## How long it is kept

Until you archive, retract, delete, or remove the files.

- `archive` moves a record or handoff out of the active set. It remains in `archive/` and can still be searched with `include_archived` or exported.
- `retract` keeps the item and records the reason you passed.
- `delete --yes` unlinks that one file.
- Uninstall does not delete the store.
- Removing `cache/` drops optional diagnostics and run logs. StateLore reads Markdown on the next command. Preserve the transaction marker and any pending write intent during store recovery.

To remove a project store, export first if you still want a copy, then delete that store directory. Confirm the path with `statelore doctor` or by passing `--store` so you do not delete a different project.

Backups under the config directory are copies of instruction and skill files from before an install, not copies of your notes. You can delete old `<config>/backups/<stamp>` directories after a rollback you no longer need. Keep the latest one until you are sure the install is the one you want.

## Sharing a store

An export is an ordinary JSON file or a directory of Markdown. Treat it as the same sensitivity as the notes. There is no encryption step and no redaction pass beyond the secret check that ran at write time.
