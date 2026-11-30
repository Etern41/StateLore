# RC1 qualification record

The original qualified candidate was `54da77d732a9182d2100a98237366e68a0b33708`. Its CI matrix passed on Ubuntu, Windows, and macOS. The live trials used separate WSL profiles and synthetic workspaces. [CI run](https://github.com/Etern41/StateLore/actions/runs/46467041142) · [Redacted receipts](../../benchmarks/results/rc1-qualification.json)

## Paired model pilot

Each arm ran six fixtures twice. Every fixture used `gpt-6.2-sol` at `xhigh`, two independent sessions, workspace-write permissions, and a fixed byte-level grader. Fixture order varied across arms and repeats. Local add-on memories were off by default in the native profile. The Markdown arm received a prepared handoff containing the same facts. Its preparation time was outside the measured interval.

| Arm | Successful trajectories | Median elapsed, s | Median input tokens | Median shell calls |
| --- | ---: | ---: | ---: | ---: |
| Native Codex | 2/12 | 36.7 | 186,144 | 11 |
| Manual Markdown | 11/12 | 31.3 | 157,793 | 9 |
| StateLore 0.2.0 | 11/12 | 51.4 | 258,330 | 13.5 |
| StateLore 0.3.0rc1 | 11/12 | 48.9 | 210,951 | 15 |

The RC1 formatting failure omitted one punctuation mark and failed the original grader. Native Codex passed the two branch-abstention cases. Input totals include cached input. The evidence retains the provider's separate output and reasoning fields without adding them together. It does not convert tokens into subscription cost. The sample covers this workload and host configuration.

## Live qualification and failed attempts

- Codex CLI 0.169.0 delivered a native hook reminder, retrieved the relevant memory through the CLI, saved a handoff, and applied its exact value in a fresh session. The initial prototype asked for a second confirmation even though the user had authorized the edit. The packaged change clarified how a matching handoff supplies low-risk task details under current user authorization.
- The first isolated WSL host lacked its matching code-mode executable. Both the unmodified host run and the direct tool probe failed. The complete upstream component restored tool access. Hook trust was granted through the native interface.
- Compaction and interrupt receipts and post-crash resume came from isolated Codex processes. A no-memory request produced no StateLore commands or state entry. A normal stop did not schedule an added model turn.
- Cursor Agent CLI `2026.11.22-e9042b2` used its own signed-in profile and sandbox. The candidate's Codex handoff contained the exact phrase in `open_work`. The first grade checked only `summary` and `next_step`, so its negative field is preserved alongside the proof linking the handoff and Cursor result. Cursor Desktop and literal model reading of `SKILL.md` were not verified in these trials.

## Reproducibility

The archive retains per-trial grades, provider usage, hook and checkpoint receipts, and the addressed handoff linkage. Host logs, prompts, local paths, and account data are outside this archive. Given the original local receipts, run `python benchmarks/rc1_evidence.py dist/qualification dist/final-perf-0-1k.json --out benchmarks/results/rc1-qualification.json` to regenerate the archive. The synthetic fixture used by the CLI smoke is documented separately. [Smoke method](../compatibility.md#bounded-live-pilot)

The performance portion identifies `79619a1b01ac4b4bb2dd2da8351d39bca0989f9d` as its measured source. It covers 0 and 1,000 records. The follow-up candidate changed the skill and installer guidance. The broader CLI timing and earlier 0.2.0 comparison are documented with their own revisions. [Performance method](rc-performance.md)
