# Project state

## Actual preview status

The 0.3.0rc8 preview is a separate [GitHub pre-release](https://github.com/Etern41/StateLore/releases/tag/v0.3.0rc8). PyPI and the latest stable GitHub release remain at version 0.2.0. [PyPI package](https://pypi.org/project/statelore/)

Automatic recovery in a fresh session was verified for a planned pause in WSL with Codex CLI 0.169.0. Recovery after a forced process kill is outside the preview's support scope. [IDE compatibility](ide-compatibility.md)

The last stable release is [0.2.0](https://github.com/Etern41/StateLore/releases/tag/v0.2.0) at `5b16000709d942db57e03d76c6f6e4e979971e53`. The starting candidate for the dependency-aware compiler is `54da77d732a9182d2100a98237366e68a0b33708` (`0.3.0rc1`). Its exact CI and live evidence are preserved separately. [RC1 qualification](benchmarks/rc1-qualification.md)

## Dependency-aware compiler

- Stabilized baseline `0ca9bd31e7fa6934677650e6237085f2c5c82ddb` fixes serialized brief admission, archive identity and unreadable retirement history, Git applicability, lifecycle boundaries, and host detection. The exact archive passed 142 tests on Windows and all 144 in WSL. Windows skipped the symlink and case-distinct filename tests.
- Gate S keeps canonical Markdown for the runtime. Strict projection retained manual-edit freshness and slowed fresh recovery. Canonical SQLite accelerated matched recovery and writes on isolated copies. It failed the storage replacement and legacy migration gates. [Comparison and decision](benchmarks/dependency-storage.md)
- The compiler resolves explicit links to currently applicable replacements and expands their conflict groups on a fresh snapshot. A positive-ID read missed an inserted conflict in the ablation. Confirming a memo hit against the complete snapshot cost more than compiling at 10,000 records. [Task-view observations](../benchmarks/results/dependency-views.json)
- Apply the supported-host qualification and build the candidate at the chosen revision. Real-store migration, a changed default storage contract, and publication require separate owner decisions.

## Decisions and evidence

- Markdown schema v1 remains canonical. Related edits use a bounded journal with preimage checks and a generation fence. Approved stores keep trusted journal intent outside the connected project. CLI reads reconcile external content by scanning Markdown.
- The index spike measured FTS5 gains on large fixtures and exposed small-store overhead and missing partial-term matches. The candidate retains one scan-based lexical scorer and removes eager index writes. See the [reproducible comparison](benchmarks/rc-performance.md).
- A host can receive a fixed recall reminder. Session state tracks issuance and observable work boundaries. The stop hook returns without asking for another model turn.
- Briefs prioritize the handoff, linked records, and incomplete or conflicting context. `--max-chars` measures the rendered Unicode characters including the final newline.
- A connection now binds to the physical directory. Owners reconfirm legacy grants or replaced directories. User Markdown and explicit historical lookup remain available.

## Qualification

The final local code checks passed on Windows Python 3.12 and WSL Python 3.12. Windows skipped the symlink case that its test account could not create. WSL ran that case. The upgrade rehearsal used the published 0.2.0 package and verified repeat setup, note preservation, and rollback from the rebuilt wheel.

The [compatibility matrix](compatibility.md) records which host gates have evidence. [Performance and retrieval measurements](benchmarks/rc-performance.md) are pinned to their inputs. Known-task recovery still scans the canonical files to detect manual changes. Release publication requires the owner's separate decision.
