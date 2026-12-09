# Update, rollback, and uninstall

## Update

StateLore does not update itself or check the network for releases. For a PyPI installation, run `pipx upgrade statelore` (or use the same package manager you originally used). An update of the CLI does not replace a previously installed project skill. Update the integration you already use; don't switch layouts just to upgrade.

- **Portable project:** follow the steps below.
- **Quiet user profile:** run `statelore setup --quiet`, then `statelore setup --yes PLAN_ID` with that exact new plan.
- **Legacy profile:** if you intentionally use the hook-enabled profile, preview it with `statelore setup` and apply its new plan only after reviewing it.

If your notes are in the user store, they stay there. A store inside the project is not moved and is not read until you run `statelore store allow` in a terminal. A plan saved by an older version is not applied; preview again.

A file that still matches the packaged bytes is skipped. A file StateLore installed, which you later edited, is left alone unless you pass `--force`. `--force` replaces an owned skill or rule file, and it can restore a drifted instruction block. Text outside the sentinel is still preserved. `--force` does not grant permission to edit MCP configuration or memory.

If a previous install was interrupted, the command stops and points you at rollback. Do not delete the journal by hand. Rollback is what knows which files were written.

### Upgrade a portable project

Upgrade the CLI to 0.3.1 or later in the environment you use for the project. The 0.3.1 skill uses `--explain`, which older CLIs do not support. Generate a fresh preview in your checkout, review it and apply its exact ID. Open a new agent session so it loads the updated skill. The old skill still works with the updated CLI but does not explain refusals.

```bash
statelore install --scope project --targets portable
statelore install --scope project --yes PLAN_ID
```

When switching between the portable and legacy managed layouts, run `statelore uninstall --scope project` from the checkout to review the removal. Confirm it with `statelore uninstall --scope project --yes` before previewing the new layout.

Skill files already provided by the repository that match the packaged bytes stay under the repository's ownership. Uninstall preserves those files and leaves both user and project memory in place. If a repository-owned copy is from an older release, the installer refuses to overwrite it. Review and update it in source control instead of using `--force`.

## Rollback

```bash
statelore rollback --scope user --yes
```

Use `--scope project` from the affected checkout for a project installation. Rollback reads the journal if one exists, otherwise the install manifest. For each file this install actually changed:

- If the current bytes still match the installed checksum, the backup is restored. A file this install created, with no earlier backup, is removed.
- If the write never landed, the original file is already in place and is left as it is.
- If you edited the file after install, it is left untouched and rollback reports a partial result. The journal stays in place so the command can be repeated. Files already restored are not changed again.
- A backup path outside the config directory is ignored.

Rollback does not delete memory records. It also does not try to undo notes you wrote after the install.

## Uninstall

```bash
statelore uninstall --scope project
statelore uninstall --scope project --yes
```

Uninstall removes the skill files and the Cursor rule when their checksum still matches the manifest. It removes only the sentinel block from instruction files. If StateLore created an instruction file and nothing remains outside the block, that file is deleted. Your other paragraphs stay.

A file that drifted is named in `left_in_place` and is not deleted. The manifest is removed after the safe files are handled. A receipt is written under `<config>/uninstall-receipts/`. Memory, archives, and exports are not part of uninstall.

To delete memory itself:

```bash
statelore export --output ./memory-export.json
statelore delete <id> --yes
```

Deleting the store directory is a manual step. StateLore will not remove a store as a side effect of uninstall. See [data-retention.md](data-retention.md).
