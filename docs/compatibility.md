# Compatibility

This page says what 0.2.0 installs and what was actually executed. A hook file is not a live session.

## Lifecycle

| Application | User-level files | Automatic recovery | Automatic checkpoint | Live session in this release |
| --- | --- | --- | --- | --- |
| Codex | `~/.agents/skills/statelore`, `~/.codex/AGENTS.md`, `~/.codex/hooks.json` | Session start and the first substantial prompt, once per session | Later work can request another save, up to three times | Codex CLI 0.169.0, Windows, isolated profile. See the live notes below. |
| Cursor | `~/.agents/skills/statelore`, `~/.cursor/hooks.json` | Session start, once per session | One stop follow-up after a substantial prompt | Not run. Cursor 3.32.10 is installed. A chat was not started in the owner's profile. |
| Claude Code | Skill or a short `CLAUDE.md` pointer, `~/.claude/settings.json` | Session start and the first substantial prompt | Skill and the agent's own save. Stop does not force another turn. | Not run. The `claude` command was not on `PATH`. |
| Antigravity | `~/.agents/skills/statelore` only | Skill | Skill | Hooks are not installed. The contract was not confirmed. |
| Other agents | Skill and CLI | The agent runs `statelore brief` | The agent runs `statelore note` or `statelore handoff` | Manual CLI only. |

Handler tests cover the JSON each application documents, deduplication, cancellation, empty projects, and merging an existing hook file. One test spawns `python -m statelore hook` as a process. That is the command the install writes. It is not the application starting a session.

## This revision

- Windows, CPython 3.12: `pytest`, `ruff`, and strict `mypy`.
- The context benchmark in `docs/benchmarks/context-size.md`, with tiktoken `o200k_base`. No model API was called.
- Windows symlink creation can fail with WinError 1314. Those assertions run where the link can be created.

Earlier releases were checked by `.github/workflows/ci.yml` on their own commits: Ubuntu 3.11, 3.12, and 3.13, Windows 3.12, and macOS 3.12. A green run of the 0.2.0 commit is the confirmation for this revision.

## Codex CLI live session

Codex CLI 0.169.0 on Windows, isolated `CODEX_HOME`, disposable project. The prompts did not name StateLore.

- A new session ran `statelore brief` and wrote `NOTES.md` from the stored decision not to use a database.
- The stop hook ran. The model saved nothing, because the decision was already stored.
- A later turn in the same thread saved handoff `ho-20261129-185547-56660099`, next step: mention `NOTES.md` in `README.md`.
- An independent session ran `statelore brief` and answered with that decision and that next step. Its stop hook also saved nothing new.

Provider usage for those three turns: 484,608 input tokens, including 422,528 cached input tokens, and 1,317 output tokens. Cached tokens are included in the input figure, not added again. No reasoning tokens were reported.

The default sandbox blocked the shell, so the recorded run used full access in the disposable project only. `exec` cannot show the `/hooks` review screen, so the run used the documented one-shot trust bypass. An interactive install still asks the user to trust the hook once.

## Not claimed

- No Mac was used outside GitHub-hosted macOS.
- Cursor, Claude Code, and Antigravity did not run a live session.
- A cloud agent does not see this machine's store unless that environment can read it. StateLore does not copy it there.
- Python 3.11 and 3.13 are in the Ubuntu CI jobs. The local run used 3.12.
