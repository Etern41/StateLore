# Nearby tools

This comparison is a scope note from public project descriptions reviewed on 2026-11-29. Those projects can change. Nothing here is a benchmark, a uniqueness claim, or a measurement of tokens saved.

StateLore is a zero-dependency local CLI. Notes are Markdown. Epistemic status is explicit (`verified`, `observed`, `tentative`, plus supersedes and conflicts). There is no server, no embeddings index, and no default network call. Install and rollback are part of the tool because it also writes a skill into a project.

Other public work solves overlapping problems differently:

- Hosted memory services, including the product at agentcontinuity.net, keep memory behind an API or MCP endpoint. StateLore keeps the files on disk and does not require an account.
- GitHub projects already named agent-continuity exist. That name was rejected for this tool so the two are not confused. See [PROJECT_STATE.md](PROJECT_STATE.md).
- ai-memory is a git-backed Markdown wiki with a server, hooks, and an optional model step, aimed at sharing across machines and people. StateLore has no server and no sync.
- cross-agent-memory and engram-mcp use a local database and embeddings, and they are reached through MCP. StateLore does not embed text and does not open a server.
- deja-vu indexes transcripts. StateLore does not read chat history. You choose what becomes a note or a handoff.
- Formats and tools such as ctxbaton, ctxrelay, agent-waymark, cairnkeep, A2CR WorkBaton, and thread-keeper also move context between sessions. StateLore's handoff is one Markdown file with a task, a checkout, and a branch, plus a rule that parallel tasks stay ambiguous.

If you need semantic search over a large corpus, a team wiki, or a phone-home sync, one of those designs is the closer fit. StateLore is the fit when the requirement is a readable local store, an explicit trust label, and an installer that can be rolled back.

StateLore's installer re-reads every file in the plan you confirmed, a directory shipped inside a clone is not loaded as your memory, and the JSON brief uses the same character budget as the text brief. A newer or less confident note does not hide a verified one unless the writer passes `--force-supersede`.
