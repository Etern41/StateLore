# Install

For a new project, start with the [isolated portable pilot](#isolate-a-live-pilot). The portable target installs the project skill. Installation leaves memory in place and limits changes to the files listed in the plan.

## Legacy install options

For a quiet user-wide setup, install the candidate wheel, then preview once per user. Plain `setup` selects the legacy hook-enabled profile.

```bash
statelore setup --quiet
statelore setup --yes PLAN
```

The first command saves a plan for this StateLore version and prints its id. Each preview is a separate file, so a second preview does not replace the first. On a terminal, StateLore can ask you to apply the plan it just printed. `--yes PLAN` applies that id. `--yes` without an id applies a plan only when one preview is waiting. If a listed file changed after the preview, or the package was upgraded, nothing from that plan is written. The plan files live in the StateLore config directory and should be readable only by you.

For the legacy project layout with managed instructions, select the host targets explicitly.

```bash
statelore install --scope project --targets generic,cursor
statelore install --scope project --targets generic,cursor --yes PLAN
```

`--targets auto` starts with `generic` and suggests supported targets whose launchers it finds on `PATH`. Doctor lists configuration hints separately, including Gemini CLI and Antigravity-specific paths under `~/.gemini`. These checks do not launch the hosts or establish sign-in or live behavior. Review the preview and use an explicit `--targets` list for desktop hosts whose launchers are outside `PATH`. See [host evidence](compatibility.md#host-evidence) for verified versions and sessions.

## What gets written

The portable project target installs only `.agents/skills/statelore/`. The legacy project layout installs the following files as applicable.

- `.agents/skills/statelore/` — one skill copy. Codex, Cursor, Antigravity, and generic agents read this layout. The skill is not also copied into `.cursor/skills`, so Cursor does not load it twice.
- `AGENTS.md` — a managed block between `<!-- statelore:begin ... -->` and `<!-- statelore:end -->`. Text outside the block is kept.
- `.cursor/rules/statelore.mdc` when Cursor is targeted. `alwaysApply` is false.
- `CLAUDE.md` receives a short pointer when Claude is targeted together with another agent, so the full instructions are not duplicated. A Claude-only install puts the full block in `CLAUDE.md` and the skill in `.claude/skills/statelore/`.

User scope writes the skill under `~/.agents/skills/statelore` (or `~/.claude/skills/statelore` when Claude is the only target). Codex and Claude user instructions are updated only when those targets are selected.

The legacy user profile merges lifecycle hooks into the documented files. Quiet setup adds none and only removes StateLore-owned hooks already present; the plan lists what changes.

- Codex: `~/.codex/hooks.json`
- Cursor: `~/.cursor/hooks.json`
- Claude Code: `~/.claude/settings.json`
Antigravity receives the portable skill. Google documents hooks for the App and CLI. StateLore leaves those hooks outside this release's installation scope. [Antigravity lifecycle hooks](https://antigravity.google/docs/hooks)

Lifecycle commands are installed at user scope. Review the exact definition in the host's native trust UI. In Codex use `/hooks`, or use Settings > Hooks in the desktop app. Codex records trust for the current definition and asks for review after it changes. The definition invokes the Python executable that runs the installer with `-I -m statelore`, which isolates package imports from the project directory. Keep that interpreter and its installed package available to the host. [Codex hook review](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks)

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

## Isolate a live pilot

Use a new terminal and a private disposable directory with separate `repo`, `statelore-home`, and `codex-home` subdirectories. Place synthetic task files in `repo` and initialize Git there for the first smoke trajectory. Install the wheel from the exact candidate revision into a dedicated environment and verify `python -I -m statelore --version` with that interpreter. Set `STATELORE_HOME` and `CODEX_HOME` only for the pilot terminal. Keep the StateLore store outside the checkout.

Check which system and user instructions, skills, and hooks the host loads before counting a run. A separate `CODEX_HOME` isolates Codex state. Use a clean OS profile if shared home customization would otherwise affect the comparison. Keep managed host policy in force. [Codex config locations](https://learn.chatgpt.com/docs/config-file/config-basic), [Codex hook sources](https://learn.chatgpt.com/docs/hooks#where-codex-looks-for-hooks)

From the disposable checkout, run the preview with the candidate wheel installed in the active environment. Review the plan, then replace `PLAN_ID` in the second command with the ID printed by the preview.

```bash
statelore install --scope project --targets portable
statelore install --scope project --yes PLAN_ID
```

The plan installs only `.agents/skills/statelore/` in the checkout and leaves `AGENTS.md` and hooks untouched.

Verify the sandbox before signing in. On Windows use `codex sandbox -P :workspace -C <repo> <command>` with a harmless workspace operation. In the live session grant the writable StateLore directory explicitly. Limit writes to the disposable checkout and this store. Keep the directory containing the Codex login outside the additional writable roots.

```text
codex --no-daemon -C <repo> -s workspace-write -a on-request --add-dir <statelore-home>
```

Use the normal sign-in flow for the isolated profile and the existing authorized subscription. Trust the disposable workspace in the native client. Keep interactive confirmation for permission requests. Continue with the [bounded pilot](compatibility.md#bounded-live-pilot) after preflight succeeds. Keep revision, platform, permission mode, timings, and redacted receipts. At the end, remove the disposable profiles and store under the pilot directory after preserving those receipts.

For the Cursor recovery leg, start a separate local instance with `cursor --new-window --user-data-dir <cursor-home> <repo>` from the pilot terminal. This selects separate editor data. Cursor still has its native user hook search path. Confirm the project skill is available and that a shell command from the local agent can reach the dedicated interpreter and approved store. [Cursor hook sources](https://cursor.com/docs/hooks#configuration), [Cursor skill directories](https://cursor.com/docs/skills#skill-directories)

### Legacy hook-enabled pilot

Use a separate disposable checkout to test the legacy managed layout. Preview a project install with `--targets generic,codex,cursor` and apply the reviewed plan by ID. This installs the skill for both hosts.

To exercise the Codex adapter, generate a fixture from the same hook definitions as the installer. Run the following with the pilot interpreter while the disposable `CODEX_HOME` is empty. The user-scope installer uses the OS home directory, so changing only `CODEX_HOME` does not redirect its writes.

```text
python -I -c "import os; from pathlib import Path; from statelore.lifecycle import merge_hook_config; (Path(os.environ['CODEX_HOME']) / 'hooks.json').open('x', encoding='utf-8').write(merge_hook_config('codex', '{}'))"
```

Review the hook file before signing in, then trust the reviewed definitions in the native client.
