# Does “install and forget” hold?

## Decision

Do not market a new memory layer for every coding agent. Built-in resume is the first choice when returning to the same conversation. A short Markdown note is often sufficient when a teammate can verify it. StateLore is worth keeping as a local, opt-in pilot for **fresh-session handoff of work that is still in the working tree**. Grow it only if the whole journey is both reliable and easier than those alternatives.

## Who has the problem

The clearest prospective users regularly hit a session boundary and reopen a dirty checkout with unresolved decisions: people who switch agents, manage several tasks on one branch, or have long-running local sessions that lose context. An everyday user resuming a normal live thread does not need this extra layer. A possible future team buyer is the engineering/platform lead who needs scoped, inspectable handoffs without copying conversation transcripts; nobody has yet been shown willing to pay.

| Evidence | What it shows | What it does not show |
| --- | --- | --- |
| [Codex #57806](https://github.com/openai/codex/issues/57806) and [#33789](https://github.com/openai/codex/issues/33789) | Reports of a saved worklog not being used, and untracked files disappearing in a transfer. | User-wide frequency or a current unsolved bug on every host. |
| [Claude Code #95893](https://github.com/anthropics/claude-code/issues/95893) and [OpenCode #44798](https://github.com/anomalyco/opencode/issues/44798) | Users reported interrupted work or asked for better pickup. The former issue was closed as completed, the latter as not planned. | An enduring gap specific to those products. |
| [VS Code sessions and handoff](https://code.visualstudio.com/docs/agents/concepts/sessions) | Some native handoffs already carry the full conversation. | Worktree/evidence verification when a fresh context lacks that conversation. |
| [Entire CLI](https://github.com/entireio/cli), its [privacy documentation](https://github.com/entireio/cli/blob/main/docs/security-and-privacy.md), and [agent-checkpoint](https://github.com/gabe-ochoa/agent-checkpoint) | One-time automated capture and local, verifiable named checkpoints already exist. | Any unique StateLore advantage. Local-only, minimal records and stale-state rejection are the proposed differentiation, not an established win. |
| [Handoff Debt](https://aclanthology.org/2026.emnlp-main.738/) and [HSC-Bench](https://arxiv.org/abs/2610.36523) | Task-state loss is measurable; finding evidence and continuing successfully are different outcomes. | That StateLore beats native resume, a good note, or another checkpoint tool. |

In the frozen worktree comparison, StateLore and carefully maintained Markdown with file hashes both got 6/6. Commit and status alone missed three stale changes. It supports the **verification layer**; it does not show better productivity, less token use, or a monetizable advantage. [Entire's pricing](https://entire.com/pricing) is another reason not to infer buying intent from category attention.

## What one-time installation should mean

- The user installs once and does not mention StateLore or type a save command in normal work.
- In a supported agent, a **planned** pause or handoff with a named task and unfinished next step can trigger checkpointing before the last response. The next fresh session can recover it when asked to continue that task. Normal one-off questions do not call StateLore. Notes remain local, and StateLore does not call a model or read a conversation transcript.
- An agent cannot reconstruct decisions from a Git diff, and it cannot save work it never observed. [Codex's hook docs](https://learn.chatgpt.com/docs/hooks) say switching or closing a session may not immediately fire SessionEnd. An unexpected kill is recoverable only to the last durable checkpoint. Do not promise universal silent automation: the editor's selected agent must invoke the skill and permit the local CLI.
- Preserve the terminal fallback. Do not add a competing watcher, duplicate journal, always-on MCP server, or per-turn hook simply to simulate universality.

## Observed result

**One controlled install-and-forget journey passed on WSL with Codex CLI 0.169.0.** We installed the portable skill once into a disposable Git checkout and used four separate native turns under the normal workspace sandbox. The ordinary request made zero tool calls. The planned pause produced exactly one successful save with the expected record and left the only expected uncommitted file. A fresh session made one successful recovery call and inserted the exact previously withheld line into README. After the worktree changed, another fresh session actually ran the recovery command, got an empty payload and left README untouched. Prompts never told Codex to run a StateLore command. [Redacted observation log](../benchmarks/results/install-forget-wsl-2026-12-08.jsonl).

This is direct use in a native environment, **not field dogfooding or a vendor comparison**. No hard-kill recovery, central onboarding, token savings, or automatic pickup in a Windows desktop IDE was verified. The older Windows and Linux integration results remain separate observations.

## Evidence required before release

The included [native gate](../benchmarks/install_forget_gate.py) runs under an already signed-in Codex CLI with its normal workspace sandbox. Use an isolated Git repository and a temp memory directory outside it. One planned pause, one fresh positive continuation, one changed-file control, one ordinary question. Prompts are in ordinary Russian and do **not** name StateLore. A random label exists only in the initial prompt; later use must be demonstrated by command results and by the expected file change. The harness stops when a stage fails; a skipped stage is not a pass. A model's answer alone is not proof of saving, using or withholding a record. Cap permissions at the disposable lab; never loosen host rules to make the experiment pass.

```console
python benchmarks/install_forget_gate.py --codex /path/to/codex --statelore /path/to/statelore
```

Even a fully successful controlled journey is only one environment and one task. Next, dogfood with naturally occurring unfinished work, then observe several voluntary handoffs with at least two people who already hit the problem. Compare native resume on the same host, a new-chat one-file Markdown handoff (including prep), and StateLore. Count user actions, duplicate/repeated work, incorrect resumes, end-to-end time, and input/output tokens. Trade off capture effort against recovery benefit. If it doesn't reduce work without adding errors, keep the verification CLI small and free. Consider onboarding or team integration only after independent users ask to keep it.
