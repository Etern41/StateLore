# StateLore: continuation verification

## The use case

A developer comes back after a chat ended, changes runner, or hands work to a teammate. The repository alone cannot tell them which action was withdrawn, what already happened, or whether the earlier test still describes the current worktree. StateLore keeps those facts in project-scoped Markdown and selects applicable material. When the evidence does not justify a continuation, it reports why. It does not import permission or run the remembered action.

On an already adequate single-runner workflow, native resume or a short Markdown note is often enough. Do not install StateLore merely to shorten ordinary prompts.

## Qualify the quiet pilot

With the candidate wheel installed in an isolated environment, pass the path to its CLI:

```console
python benchmarks/quiet_release_smoke.py /path/to/venv/bin/statelore
```

On Windows use the path to `Scripts/statelore.exe`. The smoke test creates a disposable home and Git repository. It checks the quiet installer, named-task selection, unchanged uncommitted work, stale abstention and rollback. It never uses an agent, reads a real user's memory, or relaxes permissions. The six-case [worktree comparison](../benchmarks/wip_comparison.py) is a separate baseline test.

**Release gate:** an independent native Codex session must recover the correct named handoff without being told the StateLore command; an ordinary turn must make no StateLore call; a changed-file control must not return the saved marker. Run with the host's normal security settings. One full controlled RC8 scenario passed in WSL with Codex CLI 0.169.0. Windows desktop remains unverified. [Observed host outcomes](compatibility.md#quiet-pilot-qualification).

## Paired comparison

In one paired case, all three approaches correctly computed `2.52` and declined to proceed after the rules changed.

| Approach | Continuation time |
| --- | ---: |
| StateLore | 25.1 s |
| Markdown with a prepared note | 33.7 s |
| Open native chat | 17.6 s |

Human preparation time was not measured, and the elapsed times provide no evidence of token savings.

## Reproduce the prior receipt checks

```console
python benchmarks/resume_acceptance.py
python -m pytest
```

The acceptance runner creates separate disposable Git workspaces and memory stores and calls the real CLI. It verifies exact status, reason codes, absence of remembered next-step text and authorization, and sensitive-text withholding. The positive control is a matched, unchanged checkpoint. Other scenarios exercise hidden untracked files, same SHA and dirty count with changed evidence, blocked/completed tasks, another branch, competing successors, and missing/off-branch/withheld evidence. The receipts do not assert that a particular tool call was actually performed. A zero exit from the CLI means that it returned a report, not that continuation is safe.

This is evidence for the CLI contract, not live model behavior, token savings, or customer demand. Git-backed receipts are only one part of evidence validation; non-Git workspaces lack Git revision checks. Git cannot attest to an external action or validate an old test by itself. Use an independent receipt for side effects and rerun invalidated checks. Quiet-mode digests cover only the bounded local inputs stated in [the worktree contract](wip-continuity.md); they do not attest to an external result.

## Strength of evidence

- **Historical compatibility:** Codex CLI and Cursor Agent CLI exchanged a handoff in controlled workspaces. This is not a claim about all hosts or current versions. [Compatibility and receipts](compatibility.md)
- **Historical controlled pilot:** RC1 and prepared manual Markdown succeeded in 11/12 runs each. Median elapsed time was 48.9s and 31.3s respectively; median input 210,951 and 157,793, including cache. Markdown preparation was excluded. The current candidate does not inherit evidence of savings from those runs. [RC1 pilot](benchmarks/rc1-qualification.md)
- **Storage decision:** retain Markdown and existing ownership rules. The isolated SQLite experiment changed the authority model and failed migration/admission requirements. [Storage tradeoffs](benchmarks/dependency-storage.md)

## Next product experiment

Use the same frozen checkout, full working-tree state, original goal, prewritten evidence, and later user correction for each arm: native resume where available, a strong human Markdown note, existing `agent_ctx`, and the candidate. Keep model and effort fixed; counterbalance order and grade resulting diffs and observed actions against preregistered checks. Include clean continuation, stale evidence, a falsely completed earlier task, and a recorded action that must not repeat. Count preparation + recovery + verification, paired by task. Capture success, false resumes, repeat side effects, time and input/cache/output separately. Stop expanding the product if a stronger comparator delivers the same result with less work. Do not convert a small pilot or synthetic guard suite into a general savings claim.

[Handoff Debt](https://aclanthology.org/2026.emnlp-main.738/) measures rediscovery across interrupted software tasks and does not establish that one structured handoff dominates a good prose note. [HSC-Bench](https://arxiv.org/abs/2610.36523) distinguishes locating relevant evidence from actually continuing task work. [SWE-Residual](https://arxiv.org/abs/2610.25899) motivates the false-completion control.
