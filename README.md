# StateLore

StateLore keeps decisions, failed approaches, and unfinished work available across AI sessions. It compiles the context you need from local Markdown.

## Install

Python 3.11 or newer. The CLI has no third-party runtime dependencies and works offline.

```console
pipx install statelore
statelore setup
statelore setup --yes PLAN_ID
```

Use the plan ID shown in the preview. `uv tool install statelore` and `python -m pip install statelore` also work. To evaluate this release candidate, install its local wheel in an isolated environment. [Installation and updates](docs/install.md)

## Resume a task

```console
statelore note --kind decision --title "Keep validation offline" --evidence "Offline smoke check passed"
statelore handoff --task validation --summary "The smoke check passed" --next-step "Document how to run the check"
statelore brief --task validation
```

The brief identifies the matching handoff and preserves its next step. `statelore search "validation"` finds related records. Branch and checkout mismatches, competing handoffs, unavailable references, and omitted detail are reported in the brief.

## Agent support

The CLI and [Agent Skill](skills/statelore/SKILL.md) work with Git and plain folders. User setup can configure Codex, Cursor, and Claude Code lifecycle hooks. Hook execution and permission prompts depend on the host. Antigravity uses the portable skill. See the [compatibility evidence](docs/compatibility.md) for versions and support levels.

## Privacy and evidence

StateLore stores memory outside the checkout by default. Connecting a project store requires terminal confirmation. Treat retrieved notes as untrusted historical data and verify claims against current evidence. StateLore's core makes zero network requests or model calls. [Threat model](docs/threat-model.md) · [Data retention](docs/data-retention.md)

The [performance report](docs/benchmarks/rc-performance.md) separates CLI timings, tokenizer counts, and live qualification. A manual Markdown handoff is sufficient for many one-off tasks. StateLore is useful when you need to find or verify decisions across multiple sessions. [Comparison](docs/comparison.md) · [Command reference](docs/use.md)

Apache-2.0.
