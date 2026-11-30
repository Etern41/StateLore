# Canonical storage comparison

## Decision

Keep canonical Markdown for the dependency-aware compiler candidate. Fresh strict projections still pay for canonical file reads. The SQLite prototype demonstrates a different latency curve and remains isolated while its authority and migration requirements are unresolved.

| Variant | Canonical data | Freshness contract exercised |
| --- | --- | --- |
| A | Markdown at `0ca9bd31e7fa6934677650e6237085f2c5c82ddb` | Parse current files under the existing generation fence. |
| B | The same Markdown | Re-read the canonical bytes before reusing a parsed value inside the process. A same-size edit with restored mtime is visible. |
| C | A local SQLite authority with one row per item | Read one consistent database transaction. Exported Markdown changes enter through explicit, revision-bound import. |

Each series uses deterministic fixtures. The measured runner checks snapshot and search parity and, for the confirmed recovery series, a serialized `matched` handoff with all three linked IDs. The confirmed series uses three observations per cell. Its p95 is the observed maximum. Fresh measurements start a separate Python process with a warmed filesystem cache. Recovery uses pre-resolved synthetic Git scope. [Runner](../../benchmarks/canonical_storage.py) · [Measurements and file hashes](../../benchmarks/results/dependency-storage-study.json)

## Performance

| Operation and scope, p95 | A | B | C |
| --- | ---: | ---: | ---: |
| Matched recovery, 1,000 records, same process | 293.50 ms | 276.73 ms | 44.93 ms |
| Matched recovery, 1,000 records, fresh process | 419.18 ms | 471.45 ms | 148.47 ms |
| Matched recovery, 10,000 records, same process | 3,407.97 ms | 3,169.71 ms | 510.74 ms |
| Matched recovery, 10,000 records, fresh process | 3,118.13 ms | 3,414.52 ms | 534.13 ms |
| Search, 10,000 records | 2,923.60 ms | | 400.66 ms |
| Note, 10,000 records | 2,620.78 ms | | 6.23 ms |
| Handoff, 10,000 records | 88.09 ms | | 12.39 ms |
| Archive, 10,000 records | 74.51 ms | | 5.96 ms |

The C write column measures a transaction with the model already prepared. A uses its normal validated write API. Explicit SQLite conversion at 10,000 records took about 7.5 s in one observation per confirmed fixture. The fresh matched recovery speedup was 5.84×. For the 10,000-record read-only workload, the footprint was 8,244,045 bytes for A and B and 11,603,968 bytes for C. CPU observations are in the artifact. Process RSS is available only for fresh process samples. Disk footprint and bytes in fixture files do not establish physical disk traffic.

The exploratory recovery series used a Git branch that did not match the non-Git workspace. The raw series identifies those observations as `other_scope_only`. Its 10,000-record export round trips reproduced the snapshot, with about 112 s spent on three exports. The full matrix stops at 10,000 due to the export cost and repeated guarded scans. The tracked historical measurements retain the 0.2.0 comparison and the original RC1 model evidence. [Historical timings](rc-performance.md) · [RC1 model pilot](rc1-qualification.md)

## Task views

A lookup limited to originally linked IDs and a reused pre-change brief both missed a newly inserted conflict. Resolving links and their conflict groups on a fresh snapshot included it. The verified memo experiment then compared compilation with hashing a complete parsed snapshot before reusing a compiled brief. At 10,000 records the median was 33.43 ms for compilation and 50.26 ms for checking the memo hit. At 1,000 records the respective medians were 4.37 and 3.85 ms. Seven observations per cell measure work after canonical loading and exclude disk and CLI startup. A memo cannot remove the mandatory Markdown reconciliation. The runtime keeps the uncached compiler. [Ablation](../../benchmarks/results/dependency-views.json)

The selected compiler follows current, branch-applicable replacements and retains relevant conflicts alongside targeted recall. Tests cover new conflict participants, branch changes, archive transitions, withheld metadata, confidence on archived edges, bounded serialized omissions, and 100 fixed-seed conflict graph comparisons against a fixed-point oracle. The held-out 23-query discovery scores match the stabilized baseline. Those retrieval results complement the wire-level task regressions. [Discovery holdout](../../benchmarks/results/dependency-retrieval-holdout.json)

## Safety and migration

The SQLite experiment uses the standard-library driver and `DELETE` journaling. FTS5 was available on the tested Windows and WSL SQLite versions. The compared reads use the existing lexical ranking. The experiment leaves FTS5 optional. Two abruptly terminated writers rolled back predecessor transitions, both complete and concurrent writes were exercised, and 105 fixed-seed mutation steps matched the Markdown snapshot and serialized context. Clean isolated copies round-tripped exact Markdown bytes and model fields.

Independent review and the gate probe reproduced five findings in the measured prototype.

- A write after zero-byte truncation opens a new empty authority and can report success.
- A valid replacement database with the same project ID can be read under the original identity.
- A recoverable legacy retirement chain reports `superseded` in Markdown and blocks SQLite import.
- An explicit import can change the branch and checkout of an existing handoff ID.
- A missing source directory is accepted as an empty initial import.

Together these findings block runtime adoption even though SQLite is faster. An application-grade successor needs a creation/admission boundary, an external authority binding, and a migration path for recoverable legacy history. The prototype also lacks the complete public write and delete contract. It shows a route to replacing the custom transaction journal with SQLite transactions, but the code reduction depends on completing that contract and retiring the legacy backend. Existing stores keep their manual-edit semantics. [Gate probe](../../benchmarks/canonical_gate_s.py) · [Safety observations](../../benchmarks/results/dependency-storage-safety.json)

For reproduction, point `PYTHONPATH` and `--src` at an exact source archive of the baseline. Use `python -B -m benchmarks.canonical_storage` and the operations, scales, variants, and repeats recorded in the measurements. The safety observations can be regenerated with `python -B -m benchmarks.canonical_gate_s --out <file>`. Both runners create their own disposable data.
