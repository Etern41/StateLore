# Quiet continuity pilot

A live Windows smoke test found two problems: a stale handoff could survive the short check after an interrupt, and normal prompt/stop handlers cost about 132 ms each even without output. Do not solve this with a faster handler on every turn.

## Contract

- A quiet install adds no lifecycle subscriptions. Its agent guidance does no retrieval on an ordinary turn or when the current request already provides sufficient state.
- At a real continuation boundary the current user task, not chat history, selects the handoff. The quiet path either gives the agent a bounded, explicitly historical context packet or gives it nothing. It never prompts the user, grants permission, or executes a stored step.
- For automatic use require exact Git/checkout/task evidence. An interrupted or uncertain previous turn, unsafe/missing linked evidence, an unverified dirty or unknown checkout, or an over-budget packet yields silence. Explicit diagnostics and portable manual briefs still work.
- Markdown and existing ownership rules remain authoritative. No new runtime, cache, database, network call, or schema migration. A confirmed quiet setup may remove only the tool's own legacy hooks; foreign hooks and user edits remain untouched.
- Targets that cannot reliably invoke the skill keep their native workflow. Quiet mode has no background observer: it cannot detect an event the host never reports. The skill is guidance, not a host security or approval boundary.

See [uncommitted work coverage](wip-continuity.md) for what an unchanged dirty checkout needs to qualify.

## Qualification

1. Reproduce the interruption bug on exact RC3. Test clean admission and silence for conflicts, unsupported scope, dirty state, incomplete data, and damaged lifecycle state.
2. Prove a fresh quiet install generates no hooks. Prove a legacy migration preserves foreign hooks, rejects post-preview drift, and is reversible.
3. Build and verify an opt-in candidate. Do not replace the legacy default until actual user journeys support the tradeoff. Report host coverage as tested, not universal.
