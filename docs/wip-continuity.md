# Verified uncommitted resume

Test from the user problem, not an artificial speed claim: pause a named task with a modified file and a new file, then continue from a fresh session. The intact state should offer context. Identical commit and status with changed bytes, a missing new file, replaced staged content, or unavailable evidence must stay silent. Legacy checkpoints do not acquire evidence retroactively.

- Add one optional local digest to the Markdown handoff, computed offline on save. It covers the Git status of the changed files, index state where applicable, and bounded file content. It neither stores new file contents nor transfers changes.
- Quiet continuation uses matching current evidence and the existing branch/task/trust gate. On unsupported inputs it abstains, without notifying the user. Revalidate before emission. No additional background process, storage or runtime dependency.
- Keep claims scoped to files Git reports and handoff paths that were explicitly included. This is not a full filesystem snapshot, environment fingerprint, prior-test proof or authorization.
- Compare a careful first-hand Markdown handoff, including a strong handoff with independent Git/file fingerprints, so a win over a weaker baseline cannot be mistaken for product superiority.

## Supported envelope

Same local checkout, branch and exact Git revision. Changed files reported by Git include staged changes and untracked paths. Explicit `--path` evidence can cover ignored regular files. Limit: 64 regular UTF-8 files and 2 MiB in total. Deletes, symlinks, submodules, unresolved merges, unreadable/oversized files and ambiguous scopes are not promoted to automatic context in this candidate; manual inspection remains available. Git may conceal changes in ignored or skip-worktree files; only named evidence can cover such paths. A digest witnesses the bytes and staged state observed at verification, not the environment, commands, side effects or correctness of any claimed test.
