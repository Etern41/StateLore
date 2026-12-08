# Initial product and market evidence

## Who to test with

Start with developers and small engineering teams that switch agents or branches during multi-step work and already use a manual handoff. The pain is deciding whether an old conclusion is safe to carry forward, not archiving more chat. A developer staying in one good native thread is not necessarily a customer.

Public Codex reports describe [resurrected work after compaction](https://github.com/openai/codex/issues/38931), [approval crossing chat boundaries](https://github.com/openai/codex/issues/57983) and a [request for portable, repo-aware handoff](https://github.com/openai/codex/issues/34582). These reports show examples, not frequency, conversion or willingness to pay.

## Alternatives and why to install

| Alternative | Strong reason to keep it |
| --- | --- |
| Native resume and a prepared Markdown note | Lowest setup; the human can record exactly the right facts. |
| [sessionFlow](https://github.com/HarryHeYu/sessionFlow) / [Cross-Agent Handoff](https://github.com/kristianrolando/cross-agent-handoff) | Portable session and checkpoint workflows are already available. |
| [OpenCheckpoint](https://opencheckpoint.org/specification/) | An open specification already models preconditions, evidence and recovery; don't invent a proprietary interchange spec prematurely. |
| [Handoff Check](https://www.agensi.io/skills/handoff-check) / [Agent Handoff](https://www.agensi.io/skills/agent-handoff) | Checking branch, Git and filesystem evidence is not unique. |

The tested candidate combines one branch-aware rule for search and recovery, conflicting successors rather than silent recency, and a machine-readable check that cannot grant permissions. This is a useful combination, not a uniqueness or superiority claim.

## Distribution and revenue

- Keep the Apache-2.0 CLI and reproducible validation open. Keep local Markdown authoritative. No new cloud backend or paid infrastructure is needed for the pilot.
- Distribute a candidate bundle through GitHub with verifiable artifacts and a precise compatibility statement. For [Agensi](https://www.agensi.io/docs/what-you-can-sell), do not list the full hook-dependent installation; use the standalone companion skill in this repository. [Creator submission](https://www.agensi.io/docs/submit-from-your-agent) has a preview and owner confirmation/review. No live listing is implied by these materials.
- Validate a service, not a paywall: five opt-in trial users, three independently reproducible real handoffs, then one team willing to pay for validation of its own runner-switch workflow. A fixed-scope pilot could deliver an anonymized test corpus and an actionable continuity report. No claim of revenue until an actual customer accepts terms. Do not build hosted sync, billing, or plugins before repeated demand.
