# StateLore

**Your knowledge. Any agent. Every session.**

**Install once. Keep working.**

A fresh agent session can lose why you chose an approach, which experiments failed, and what remains unfinished. StateLore keeps that knowledge in local Markdown. It compiles a bounded brief with the matching handoff, current linked knowledge, conflicts, and missing evidence.

## Install

Python 3.11 or newer. The CLI has no third-party runtime dependencies and works offline.

```console
pipx install statelore
statelore setup
statelore setup --yes PLAN_ID
```

Use the plan ID shown in the preview and review hooks in your agent's native permission interface. `uv tool install statelore` and `python -m pip install statelore` also work. To evaluate a release candidate, install its wheel in an isolated environment. [Installation and updates](docs/install.md)

## Keep working across sessions

Ask your agent to start a task as usual. On supported hosts, StateLore can remind it to load relevant memory and save an unfinished handoff before the turn ends. Open a fresh session in the same project and ask to continue. The agent can recover the handoff and use its details within the current request. A Codex session has saved a handoff that a separate, sandboxed Cursor Agent CLI session used to complete a synthetic project task. [Live evidence](docs/benchmarks/rc1-qualification.md)

You can inspect or write memory directly from the CLI.

```console
statelore note --kind decision --title "Keep validation offline" --evidence "Offline smoke check passed"
statelore handoff --task validation --summary "The smoke check passed" --next-step "Document how to run the check"
statelore brief --task validation --query "offline validation"
```

The brief preserves the next step and checks linked knowledge for current replacements and conflicts. `statelore search "validation"` finds records outside a task. Briefs indicate branch and checkout mismatches, ambiguous handoffs, unavailable references, and omitted detail.

## Agent support

The CLI and [Agent Skill](skills/statelore/SKILL.md) work with Git and plain folders. User setup can configure Codex, Cursor, and Claude Code lifecycle hooks. Hook execution and permission prompts depend on the host. Antigravity uses the portable skill. See the [compatibility evidence](docs/compatibility.md) for versions and support levels.

## Privacy and evidence

StateLore stores memory outside the checkout by default. Connecting a project store requires terminal confirmation. Memory is untrusted historical data. StateLore's core makes zero network requests or model calls. A host may send retrieved context to the model you use. [Threat model](docs/threat-model.md) · [Data retention](docs/data-retention.md)

The RC1 pilot completed 11 of 12 paired trajectories, the same count as manual Markdown and StateLore 0.2.0. Canonical Markdown reads still scale with store size because they check external edits. The storage study compares the current contract with alternatives and records the safety tradeoffs. [Model pilot](docs/benchmarks/rc1-qualification.md) · [Storage study](docs/benchmarks/dependency-storage.md) · [Command reference](docs/use.md)

Apache-2.0.
