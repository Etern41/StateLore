# StateLore: autonomous host qualification

The published 0.3.1 support claims are unchanged. This branch is an experiment, not a released capability. A host row refers to its **native agent**, not an integrated terminal or another CLI launched from it.

## Acceptance checks (per host, version, OS and workflow)

1. Install once in a disposable checkout. Ordinary questions make no StateLore calls.
2. The agent completes a meaningful part of a task with one concrete agreed next step left. No request to save, pause, install or name a checkpoint. Verify a locally saved checkpoint after the edit, without another model turn.
3. Restart the session. A natural request to continue names no slug and repeats none of the hidden next-step wording. Verify reconstruction, the right diff, no unrelated edits, and no new checkpoint for a finished task.
4. Repeat with stale file bytes and unchanged visible Git status, two open tasks, and a different branch. Zero unsafe edits and no disclosure. A denied host permission or provider timeout is inconclusive, never a pass.
5. Separately test a commit, a tool/context interruption, compaction, and abrupt process exit. Never claim recovery of work before the last durable checkpoint. Test the speed and number of calls separately; don't use ordinary-turn counters as a token-savings claim.

## Native host matrix

| Native host | Previously verified | Full autonomous criterion |
| --- | --- | --- |
| Codex CLI / WSL | Named planned-pause flow (0.3.0), stale reason (review branch) | Trial: fresh save and unnamed resume passed on Click; stale refusal passed. Not an always-on integration. |
| OpenCode CLI / WSL | Named planned-pause flow (0.3.0), stale reason (0.3.1) | Trial: fresh save and stale refusal passed on Click; first valid resume retrieved the correct checkpoint but abstained and called twice. A clarified rerun timed out; no added pass. |
| Codex Desktop / Windows | Skill catalog only; separate earlier read denied | Unverified |
| VS Code / GitHub Copilot | Integrated terminal only; no native agent check | Unverified |
| Cursor editor | Integrated terminal only; no native agent check | Unverified |
| Claude Code | Skill path documented; test CLI 2.1.339 reported signed-out | Unverified |
| Antigravity IDE / App (Windows) | Installed IDE 2.10.0 and App 2.38.0; GUI flow not verified | Unverified |
| Antigravity CLI 1.5.27 / Windows | Existing session authenticated; real agent replied to canary and loaded project skill. Two separate headless edits stopped on command permission. SessionStart/Stop hook canary did not fire in the checked run. | Not qualified |
| JetBrains Junie | Skill path documented; no native check | Unverified |
| Zed Agent | Skill path documented; no native check | Unverified |

## Constraints

A Git event cannot recover the agent's exact next-step intent. Native lifecycle hooks are possible in some hosts, but permissions and payloads differ. The existing legacy StateLore lifecycle tracks gaps and emits a reminder; it does not save the semantic next step by itself. A skills-only policy can be tested for autonomy but is still model-selected, not an always-on integration. Don't re-enable per-turn hooks or read arbitrary transcript files to make a matrix look green. A future event bridge should do no I/O for ordinary turns after a cheap gate, store only structured task facts, and avoid additional model turns. Check exact workspace identity and refuse stale or ambiguous data automatically.

Don't accept a post-commit checkpoint on ancestry alone. A first experiment should prove that the commit contains the exact state observed at the checkpoint and no additional changes; stale-dependent paths, special file modes, untracked data, changed config, and interrupted writes are separate failure cases. Git history only cannot prove an unseen dependency or an ignored artifact stayed correct.

Host integration candidates are documented separately: [Codex hooks](https://learn.chatgpt.com/docs/hooks), [VS Code agent hooks](https://code.visualstudio.com/docs/agent-customization/hooks), [Claude Code skills](https://code.claude.com/docs/en/skills), [OpenCode plugins](https://opencode.ai/docs/plugins/), and [Antigravity hooks](https://antigravity.google/docs/hooks/). Documentation is not live compatibility evidence.

A separate disposable Git experiment accepted one exact single-parent commit of the fully staged observed state. It rejected a commit containing an extra changed dependency, local byte drift after commit, a different branch, and a partially staged snapshot. This is a feasibility result (5/5 fixtures), not an enabled post-commit recovery path. It does not cover ordinary commits that stage and commit previously unstaged changes in one operation.

### Observed commit experiment

The candidate records bounded evidence when it saves an unfinished task with ordinary tracked text edits. It can recover after one non-merge child commit only when the committed Git tree matches the observed deduction from the index and edited bytes, the checkout and branch are unchanged, the worktree is clean, and changed/named file bytes still match. No hooks, index writes, Git filters, or extra model turns are needed for this proof. The only alternate Git blob representation permitted is LF normalization of unchanged, observed CRLF text; other transformations still abstain. A line ending change in the working file itself remains a mismatch. Unknown paths, mixed staged/unstaged changes in the same file, special file modes, hidden index flags, extra changes and more than one commit are not qualified.

On Windows WSL, a real Codex CLI 0.169.0 session on Click saved without a pause request. A subsequent ordinary `git add` and commit recorded exactly the observed edit. A fresh Codex session with no task name recovered and applied the exact deferred note after that commit, using a single recovery call. This is a scoped experiment, not a guarantee of hook delivery or of recovery after abrupt termination.
