# Context size for a synthetic resume task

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
| 10 | 213 | 53 | 1795 | 1069 | 823 | 8411 | 0.0083 | yes |
| 42 | 213 | 53 | 7875 | 1069 | 823 | 38583 | 0.0317 | yes |
| 82 | 213 | 53 | 15475 | 1069 | 823 | 76303 | 0.0425 | yes |

## How to read this

The brief stays bounded while the notes grow. That compares context size with rereading
every stored record. It is not a full agent session.

One manual handoff is smaller than the brief plus the skill. The extra cost is the
fence and the skill text. The brief still returns the planted facts after filler is added.

At 82 records the brief is 823 characters
and the notes are 76303 characters.

Not measured: model calls, cached tokens, reasoning tokens, agent tool calls, or money.

Reproduce: `python -m pip install tiktoken` then `python benchmarks/context_size.py`.
Without tiktoken, token cells are `n/a`.
