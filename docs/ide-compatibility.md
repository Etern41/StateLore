# StateLore across IDEs

## Support and evidence

- In 0.3.0, planned-pause recovery in fresh sessions was verified on Click and Task in WSL with Codex CLI 0.169.0 and OpenCode 2.4.6. [Controlled qualification](release-validation-0.3.0.md)
- On Windows, verified support for VS Code and Cursor covers their integrated PowerShell terminals only.
- The Antigravity terminal test timed out, so compatibility remains undetermined.

## Two levels of support

**Terminal:** StateLore is a standalone CLI. It can run from a system terminal or an IDE terminal connected to the same checkout. No IDE API, plugin, editor setting or model call is needed. It follows the checkout and memory installed in the execution environment: local Windows, WSL, a dev container and SSH are distinct. A checkout on another host does not inherit local notes or an uncommitted-work fingerprint. Keep any custom `STATELORE_HOME`, `STATELORE_STORE`, and `STATELORE_CONFIG_DIR` outside the checkout: writes stop rather than falling back elsewhere when they point inside.

**Agent:** The portable project installer writes only one standard [Agent Skill](https://agentskills.io/specification) under `.agents/skills/statelore/`. Whether an editor's selected agent discovers that directory, reads its instructions, and can execute a command is a separate host permission and compatibility question. Automatic pickup is not required for the CLI and is not guaranteed by the presence of the files.

| Editor or host | Project skill path | Evidence |
| --- | --- | --- |
| VS Code / GitHub Copilot local agent | `.agents/skills/` | [Documented](https://code.visualstudio.com/docs/agents/reference/agent-skills-reference); end-to-end StateLore recovery not verified. Other harnesses and remote sessions have their own rules. |
| Cursor editor | [Agent Skills](https://cursor.com/changelog/2-4) | Agent Skills documented; automatic recovery on the installed editor not verified. |
| JetBrains Junie | `.agents/skills/` in a trusted project | [Documented](https://junie.jetbrains.com/docs/agent-skills.html). No live StateLore claim. |
| Zed Agent | `.agents/skills/` in a trusted worktree | [Documented](https://zed.dev/docs/ai/skills); user trust and host permissions still apply. No live StateLore claim. |
| Codex CLI | `.agents/skills/` | RC7: Windows app-server catalog listed exactly one enabled project skill after install. A separate RC5 live run could not read the skill under its tested policy. Neither establishes Windows automatic recovery. RC8 did pass [a controlled WSL Codex CLI journey](install-and-forget.md#observed-result); this does not qualify desktop agents. |
| OpenCode CLI | `.agents/skills/` | 2.4.6 in WSL, with the qualified model and tool permissions; see [native test](release-validation-0.3.0.md). |
| Claude Code | [`.claude/skills/` documented by Anthropic](https://code.claude.com/docs/en/skills#where-skills-live) | Portable `.agents/skills/` discovery and live StateLore recovery are not qualified. The existing project target `--targets claude` previews a Claude-specific layout; review every planned file before applying it, or use the standalone CLI. |
| Antigravity | `.agents/skills/` | [Documented](https://antigravity.google/docs/skills/), automatic recovery not verified. |
| Any editor without a matching agent | Integrated or system terminal | Same CLI workflow. No automatic pickup claim. |

## Tested on the RC7 pilot

- The final wheel passed offline install and recovery smoke on Windows and Linux. It also passed the wrong-store refusal on Windows.
- Real integrated PowerShell terminal: **VS Code 1.149.0** and **Cursor 3.33.23** both wrote a fixture checkpoint and recovered the exact expected marker using the final wheel. Disposable editor profiles were used. This is terminal integration, not an AI chat test.
- The Antigravity terminal fixture did not report completion. Do not treat this as either a compatibility pass or a product failure.
- Windows Codex app-server: project skill absent before portable install and exactly one enabled repo-scoped skill after install. This metadata check did not run a model turn.

## Install without touching IDE settings

```console
statelore install --scope project --targets portable
statelore install --scope project --yes PLAN_ID
```

Run it from the intended repo. If the repository already ships the matching skill, no installation is needed; leave that copy under the repository's ownership. For a terminal in another directory or for a multi-root IDE workspace, set the exact repo explicitly: `statelore --workspace /path/to/repo resume-context --task my-task`. Do not mix the portable target with a legacy managed layout; first review and uninstall that project layout if you want to switch. This does not delete memory. Use `statelore rollback --scope project --yes` for the last install. Check the installed files before committing anything into a shared project.

For native qualification, use an authorized disposable project, verify the expected skill and CLI are available to the actual agent, then test a correct named resume, an executed stale check that withholds the handoff, and an ordinary request that doesn't call StateLore. Verify actual tool outcomes rather than the agent's description of what it did. Do not remove protection to make an editor appear supported.
