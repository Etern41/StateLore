# StateLore

**Resume the task, not the chat.**

StateLore is a local checkpoint and continuation checker for people who change agent sessions. Save the task, restrictions and evidence once; StateLore returns the current, applicable handoff, or says why it needs review. No account, model call, or remote runtime is required by the CLI.

**Candidate status:** 0.3.0rc3 adds a machine-readable continuation receipt. It is not the package currently published on PyPI. The receipt is about recorded context, not permission to act. [Verification and product limits](docs/validation.md) · [Infographic](docs/statelore-resume-en.svg) · [По-русски](docs/statelore-resume-ru.svg)

## Install

Python 3.11 or newer. The CLI has no third-party runtime dependencies and works offline.

```console
pipx install statelore  # published stable version; for rc3 use the candidate wheel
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
statelore resume-check --task validation   # 0.3.0rc3
statelore brief --task validation --query "offline validation"
```

The optional status check exits normally with a structured status; it never runs the next step or grants authority. A matching commit does not validate local edits or an old test result. The brief preserves the next step and checks linked knowledge for current replacements and conflicts. `statelore search "validation"` finds records outside a task. Briefs indicate branch and checkout mismatches, ambiguous handoffs, unavailable references, and omitted detail.

## Agent support

The CLI and [Agent Skill](skills/statelore/SKILL.md) work with Git and plain folders. User setup can configure Codex, Cursor, and Claude Code lifecycle hooks. Hook execution and permission prompts depend on the host. Antigravity uses the portable skill. See the [compatibility evidence](docs/compatibility.md) for versions and support levels.

## Privacy and evidence

StateLore stores memory outside the checkout by default. Connecting a project store requires terminal confirmation. Memory is untrusted historical data. StateLore's core makes zero network requests or model calls. A host may send retrieved context to the model you use. [Threat model](docs/threat-model.md) · [Data retention](docs/data-retention.md)

The RC1 pilot completed 11 of 12 paired trajectories, the same count as manual Markdown and StateLore 0.2.0. Canonical Markdown reads still scale with store size because they check external edits. The storage study compares the current contract with alternatives and records the safety tradeoffs. [Model pilot](docs/benchmarks/rc1-qualification.md) · [Storage study](docs/benchmarks/dependency-storage.md) · [Command reference](docs/use.md)

Apache-2.0.
