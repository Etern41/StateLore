# Project state

Status date 2026-11-30. The last published release is [0.2.0](https://github.com/Etern41/StateLore/releases/tag/v0.2.0) at `5b16000709d942db57e03d76c6f6e4e979971e53`. Its CI and release workflows passed and PyPI lists that version. This checkout prepares local candidate `0.3.0rc1`.

## Decisions and evidence

- Markdown schema v1 remains canonical. Related edits use a bounded journal with preimage checks and a generation fence. Approved stores keep trusted journal intent outside the connected project. CLI reads reconcile external content by scanning Markdown.
- The index spike measured FTS5 gains on large fixtures and exposed small-store overhead and missing partial-term matches. The candidate retains one scan-based lexical scorer and removes eager index writes. See the [reproducible comparison](benchmarks/rc-performance.md).
- A host can receive a fixed recall reminder. Session state tracks issuance and observable work boundaries. The stop hook returns without asking for another model turn.
- Briefs prioritize the handoff, linked records, and incomplete or conflicting context. `--max-chars` measures the rendered Unicode characters including the final newline.
- A connection now binds to the physical directory. Owners reconfirm legacy grants or replaced directories. User Markdown and explicit historical lookup remain available.

## Qualification

The final local code checks passed on Windows Python 3.12 and WSL Python 3.12. Windows skipped the symlink case that its test account could not create. WSL ran that case. The upgrade rehearsal used the published 0.2.0 package and verified repeat setup, note preservation, and rollback from the rebuilt wheel.

The [compatibility matrix](compatibility.md) records which host gates have evidence. [Performance and retrieval measurements](benchmarks/rc-performance.md) are pinned to their inputs. Known-task recovery still scans the canonical files to detect manual changes. Release publication requires the owner's separate decision.
