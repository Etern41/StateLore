# Install

Install places a skill and a short instruction block so an agent can find StateLore. It does not move memory, and it does not change MCP servers, model settings, permissions, or editor settings outside the files in the plan.

The usual install is once per user:

```bash
statelore setup
statelore setup --yes PLAN
```

The first command saves a plan for this StateLore version and prints its id. Each preview is a separate file, so a second preview does not replace the first. On a terminal, StateLore can ask you to apply the plan it just printed. `--yes PLAN` applies that id. `--yes` without an id applies a plan only when one preview is waiting. If a listed file changed after the preview, or the package was upgraded, nothing from that plan is written. The plan files live in the StateLore config directory and should be readable only by you.

Project scope remains available when one checkout should carry its own skill:

```bash
statelore install --scope project --targets generic,cursor
statelore install --scope project --targets generic,cursor --yes
```

`--targets auto` selects `generic` plus any of Codex, Cursor, Claude, or Antigravity whose well-known directory is present. Detection looks only at those directories (`~/.codex`, `~/.cursor`, `~/.claude`, `~/.gemini`, `~/.antigravity`, and the same names inside the project, plus `CLAUDE.md`). It does not walk the home directory. If none of them exist, the plan is generic only.

## What gets written

Project scope, for every target except a Claude-only install:

- `.agents/skills/statelore/` — one skill copy. Codex, Cursor, Antigravity, and generic agents read this layout. The skill is not also copied into `.cursor/skills`, so Cursor does not load it twice.
- `AGENTS.md` — a managed block between `<!-- statelore:begin ... -->` and `<!-- statelore:end -->`. Text outside the block is kept.
- `.cursor/rules/statelore.mdc` when Cursor is targeted. `alwaysApply` is false.
- `CLAUDE.md` receives a short pointer when Claude is targeted together with another agent, so the full instructions are not duplicated. A Claude-only install puts the full block in `CLAUDE.md` and the skill in `.claude/skills/statelore/`.

User scope writes the skill under `~/.agents/skills/statelore` (or `~/.claude/skills/statelore` when Claude is the only target). Codex and Claude user instructions are updated only when those targets are selected.

User scope also merges lifecycle hooks into the documented files:

- Codex: `~/.codex/hooks.json`
- Cursor: `~/.cursor/hooks.json`
- Claude Code: `~/.claude/settings.json`
Antigravity receives the skill only. Its hook contract was not confirmed, so no hook file is written.

Other hooks and settings in those files stay. Invalid JSON is left unchanged. Project scope does not write these files. The application may ask you to trust the hook command once. StateLore does not accept that prompt. A hook file is not proof the application loaded it. The hook command is `python -I -m statelore`, so a project directory named `statelore` is not imported in front of the installed package.

`statelore lifecycle disable` removes those hook commands and leaves notes and the skill in place. `STATELORE_DISABLE_HOOKS=1` makes the hook return immediately without reading or writing memory. Uninstall also removes the hooks.

## Safety properties

- The plan refuses symlink targets and files larger than 1 MB.
- Whole-file products (the skill and the Cursor rule) are owned by hash. An edited copy is drift. The same version is not overwritten unless you pass `--force`.
- Instruction files are edited only inside the sentinel. A same-version edit inside the sentinel is drift and is refused unless you pass `--force`.
- Each write is copied into `<config>/backups/<stamp>-<scope>/` and recorded in a journal before the destination is replaced. A crash after the journal entry and before the write leaves the original file in place. `statelore rollback` clears that journal. A crash after the write is rolled back from the backup when the file still matches the installed checksum.
- The manifest is `<config>/installs/user.json` or `project-<hash>.json`. It is not placed inside a project store.
- A second install of the same bytes is a no-op (`skip`). It does not duplicate the instruction block.
- Reinstall does not retarget skill or instruction files you have edited. Hook files are merged: uninstall removes StateLore's commands and leaves the other settings, including settings added after install. Uninstall of a drifted skill or instruction file leaves it in place and lists it in the receipt.
- `--yes PLAN` re-reads every file that plan would write. If any of those bytes differ from the preview, apply stops before the first write and leaves the newer edits in place. Another saved plan is left untouched.

Config lives in `~/.config/statelore` on Linux, `~/Library/Application Support/statelore/config` on macOS, and `%APPDATA%\statelore` on Windows. `STATELORE_CONFIG_DIR` or `STATELORE_HOME` overrides it.

## After install

```bash
statelore doctor
```

Doctor reports the detected environment, whether the bundled skill frontmatter is valid, and whether installed files still match the manifest. It does not modify files.
