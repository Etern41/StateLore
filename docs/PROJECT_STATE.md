# Project state

The last published release is [0.2.0](https://github.com/Etern41/StateLore/releases/tag/v0.2.0) at `5b16000709d942db57e03d76c6f6e4e979971e53`. The starting candidate for the dependency-aware compiler is `54da77d732a9182d2100a98237366e68a0b33708` (`0.3.0rc1`). Its exact CI and live evidence are preserved separately. [RC1 qualification](benchmarks/rc1-qualification.md)

## Dependency-aware compiler

- Stabilize the baseline by fixing serialized brief admission, archive identity, Git applicability, lifecycle boundaries, and host detection.
- Compare the stabilized Markdown store, a strictly reconciled derivative, and SQLite as the sole authority on isolated copies. Compare the same synthetic traces and record completeness, recovery, write cost, and migration behavior before choosing a storage contract.
- Compare addressed task recovery to a full reference on the same snapshot. Include newly relevant records and conflicts, branch transitions, destructive changes, and concurrent writers. Keep a materialized view only if it provides an additional measured benefit.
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
