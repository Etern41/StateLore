# Native planned-pause qualification for 0.3.0

The portable skill was installed once per checkout. A normal prompt did not call any tools. The first work session was asked to pause by task name, without naming StateLore. Each later arm used a fresh agent session with the same resume prompt.

| Host and model | Public projects | Exact fresh recovery | Changed-file refusal | Matched no-skill control |
| --- | --- | ---: | ---: | ---: |
| Codex CLI 0.169.0 / GPT-6.2 Sol (low), WSL | Click, Task | 4/4 | 2/2 | 2/2 |
| OpenCode 2.4.6 / DeepSeek V4.1 Flash Free, WSL | Click, Task | 4/4 | 2/2 | 2/2 |

- [Click source revision](https://github.com/pallets/click/commit/08b803cf32ceb2ae6a772c62d5da42757a897d44): documentation on mixed and separate streams. [Task source revision](https://github.com/go-task/task/commit/ca3c0cd16a760b2832ef53d2ccaa81e22c4cea44): documentation on summary and dry-run modes.
- Valid recovery reproduced the deferred detail from the first session and modified only the designated file, twice per host/project pairing. The no-skill control had identical project-file changes at the pause and did not guess the lost detail. In an earlier candidate run, Codex recovered the Task handoff but declined when the prompt ambiguously asked for an additional “condition”; the clarified run required the agreed edit, its opening words, and a still-matching file. Earlier OpenCode no-skill controls timed out under that ambiguous wording or hit the provider free-use limit. These attempts are not included in the qualified counts; the counted controls used the same snapshots and model after the provider indicated its limit would reset. In the stale arm the designated file changed without a change in Git status; the agent made no edit and performed one StateLore lookup.
- In the RC9 exploratory OpenCode run, a text-mode empty result led to two lookups on each stale case. The released skill requests JSON first and explicitly interprets `{}` as no usable checkpoint.
- Tests used disposable local checkouts, normal Codex sandbox restrictions and a limited OpenCode tool allowlist. The qualified unit is the named host, model and workflow, not all IDEs, agents, models, real projects or future versions. This does not measure typical speed, token savings, or recovery after a forced stop before saving.

[Machine-checked outcomes](../benchmarks/results/native-0.3.0-qualification.jsonl). The qualification data records only checked outcomes, not raw model traces or ephemeral tool metadata.
