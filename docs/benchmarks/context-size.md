# Context size for a synthetic resume task

## 0.3.0rc1

On the same 82-record fixture, `o200k_base` with tiktoken 0.14.0 counted 187 brief tokens, 343 skill tokens, 33 hook reminder tokens, and 67 managed instruction block tokens. The brief included the planted decision, negative result, and next step. The manual handoff used 53 tokens. The historical v0.2.0 run measured 213 brief tokens and 1141 skill tokens. These counts reflect individual texts. Host discovery and provider usage depend on the host and the turn.

The remainder of this document preserves the published baseline.

Tokenizer: `o200k_base` from tiktoken, when installed. These are tokenizer counts.
They are not provider invoices, cached tokens, reasoning tokens, quota, or a live agent.

No model API was called. Quality means the brief contains the planted decision,
the planted negative result, and the planted next step.

## What was compared

- StateLore brief: one rendered brief over the synthetic store, including the untrusted-data fence.
- Manual handoff: one Markdown note with the same decision, negative result, and next step. It does not grow when unrelated notes are added.
- All notes: every record file in the store, which is the cost of rereading stored memory without a selector.
- Skill: `skills/statelore/SKILL.md`, counted separately because an agent that follows StateLore also loads that instruction text.

Each row uses the same kind of store. Filler notes are long unrelated facts.
The brief uses query `notes`, 12 records, and a 6000-character budget.

## Results

| Records | Brief tokens | Handoff tokens | All notes tokens | Skill tokens | Brief chars | Note chars | Seconds | Recovered |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 213 | 53 | 1795 | 1141 | 823 | 8411 | 0.0075 | yes |
| 42 | 213 | 53 | 7875 | 1141 | 823 | 38583 | 0.0214 | yes |
| 82 | 213 | 53 | 15475 | 1141 | 823 | 76303 | 0.0545 | yes |

## How to read this

The brief stays bounded while the notes grow. That compares context size with rereading
every stored record. It is not a full agent session.

One manual handoff is smaller than the brief plus the skill. The extra cost is the
fence and the skill text. The brief still returns the planted facts after filler is added.

At 82 records the brief is 823 characters
and the notes are 76303 characters.

The published 0.1.4 run reported 213 brief tokens, 53 handoff tokens, 15475 note tokens,
and 1069 skill tokens at 82 records. Brief, handoff, and note counts match that run.
The skill count in the table is this revision.

Not measured: model calls, cached tokens, reasoning tokens, agent tool calls, or money.

## Retrieval and lifecycle, same machine

These checks use one store with the planted decision, the planted negative result,
one superseded decision, and 200 unrelated facts. No model API was called.
A few hundred records is the inexpensive scale: each save reloads the Markdown store.

- No-query brief contains the current decision: True.
- No-query brief contains the negative result: True.
- No-query brief shows the current layout and hides the superseded one: True.
- No-query brief size: 3229 characters, 685 tokens, 0.2368 seconds.
- Search for the older decision id returned it first: True.
- Saving the same decision again added 0 files (store had 204 record files before that save).
- Two session-start hook calls on an empty project took 0.2246 seconds. The first was empty: True. The second was empty: True.

An empty project produces no recovery text. A project with memory is covered by the tables above.
The hook does not call a model. A live agent session is a separate check and is not claimed here.

## Steady-state operations

These times are for one brief, search, note, or handoff after the store already contained the records. The fixture files were written directly. Filling the store by repeating `statelore note` is slower, because each save reads the current files. That cost is not included below.

| Records already stored | Brief | Search | Note | Handoff | Fixture write |
| --- | --- | --- | --- | --- | --- |
| 200 | 0.20 s | 0.09 s | 0.25 s | 0.20 s | 0.06 s |
| 1000 | 0.97 s | 1.87 s | 0.93 s | 0.97 s | 0.24 s |

Machine: Windows, CPython 3.12, this revision. No model API was called.

Reproduce the token table with `python -m pip install tiktoken` then `python benchmarks/context_size.py`.
Reproduce the times with `python benchmarks/steady_state.py`.
Without tiktoken, token cells are `n/a`.
