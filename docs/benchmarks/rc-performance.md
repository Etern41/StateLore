# RC performance evidence

The baseline is StateLore 0.2.0 from Git commit `5b16000709d942db57e03d76c6f6e4e979971e53`. The measurements used Windows 11 build 26300 on NTFS, an AMD Ryzen 9 9955HX3D with 16 cores and 32 logical processors, CPython 3.12.10, SQLite 3.49.1, and Git 2.54.0.windows.1. The [baseline artifact](../../benchmarks/results/rc-baseline.json) holds the raw series, dispersion, corpus hashes, counters, and package measurements.

## End-to-end baseline

Each cell shows p50 / p95 in milliseconds. Each CLI call uses a new process. Timing includes process creation, Git, command execution, and pipe I/O. The OS and Python bytecode caches were warm. True cold-cache timings are unmeasured.

| Operation | 0 records | 100 records | 1,000 records | 10,000 records |
| --- | ---: | ---: | ---: | ---: |
| `--version` | 88.7 / 99.6 | | | |
| First hook on empty store | 421.0 / 455.3 | | | |
| Repeated identical hook | 263.6 / 302.5 | 256.9 / 298.4 | 252.8 / 273.2 | 281.3 / 314.9 |
| `brief --task known-task` | 235.3 / 289.3 | 337.0 / 367.4 | 1,170.7 / 1,226.6 | 9,480.8 / 9,527.9 |
| `search` | 241.2 / 260.6 | 297.1 / 329.3 | 770.4 / 845.6 | 5,804.2 / 5,952.7 |
| `note` | 286.6 / 345.2 | 418.7 / 467.8 | 1,425.1 / 1,514.1 | 13,175.4 / 13,322.6 |
| `handoff` | 317.3 / 376.4 | 432.6 / 528.3 | 1,386.2 / 1,424.3 | 14,462.4 / 16,555.7 |

Each series uses 30 samples after two discarded warmups. At 10,000 records, the four expensive operations use five samples after one warmup. Their nearest-rank p95 is the observed maximum. The median absolute deviation for the 10,000-record handoff is 1,748.4 ms. The 0-record brief measures task absence. Writes use unique inputs and remain in the store during each series. Corpus counts describe the initial number of knowledge records. The 0-record write series begins with the largest proportional change in store size.

The fixture seed is `20261130`. The corpus has 90% active and 10% archived Markdown records, plus one handoff referencing three records at nonzero scales. The search hits three planted records. Every fixture uses a separate local Git repository with fixed commit metadata. Fixture creation is outside the timed intervals. The artifact records record sizes and hashes. The hash covers record filenames and bytes. Handoff metadata includes each temporary checkout's identity.

## End-to-end release candidate

The release candidate measurements use `0.3.0rc1` source commit `93c8a5461a97af25e6f8938782e0edc77192d28f` from its own Git archive. They use the same Windows host, corpus hashes, repetition counts, and timed operations as the baseline. The two versions ran in separate sessions. Other packaging and WSL checks proceeded in parallel during candidate qualification, so host-wide load was uncontrolled. The [candidate artifact](../../benchmarks/results/rc-candidate-93c8a54.json) holds the raw samples and item counts.

The final code adds the archive filename case guard and bounded Git and outline reads after this timing run. Local regression tests verify those changes. The table reports the measured revision.

| Operation | 0 records | 100 records | 1,000 records | 10,000 records |
| --- | ---: | ---: | ---: | ---: |
| `--version` | 31.6 / 42.3 | | | |
| First hook on empty store | 148.3 / 168.0 | | | |
| Repeated identical hook | 144.8 / 156.4 | 139.4 / 147.0 | 141.9 / 155.5 | 146.9 / 163.5 |
| `brief --task known-task` | 202.1 / 223.1 | 239.5 / 264.8 | 536.1 / 571.7 | 3,455.6 / 3,554.7 |
| `search` | 142.3 / 183.0 | 181.2 / 199.9 | 483.2 / 520.9 | 3,403.4 / 3,438.9 |
| `note` | 198.8 / 221.9 | 231.6 / 276.5 | 502.6 / 578.5 | 3,090.3 / 3,263.6 |
| `handoff` | 223.8 / 249.9 | 229.8 / 243.2 | 232.4 / 253.0 | 219.8 / 229.6 |

Each cell shows p50 / p95 in milliseconds. As in the baseline, the four expensive 10,000-record series use five observations each. The first empty event and identical-event replays emit `{}` and leave `sessions.json` untouched in every measured sample. The 100 ms hook latency stretch was missed. The default known-task CLI path is 2.15× faster at 1,000 records and 2.68× faster at 10,000 by p95, with observed p95 above the 250 ms and 500 ms goals respectively.

At 1,000 and 10,000 records, note p95 improves 2.62× and 4.08×. Handoff p95 improves 5.63× and 72.12×. Search p95 improves 1.62× and 1.73×, below the 2× aim. Every measured 0- and 100-record p95 improves over 0.2.0 on this host.

Compared with the [preceding RC run](../../benchmarks/results/rc-candidate-ddab1de.json), the 1,000-record medians for recovery, search, note, and handoff are 2.1–3.4% higher. Note p95 is 11.9% higher. The 10,000-record p95 values are 2.7–8.9% lower. A separate startup check alternated the two archives for 30 calls each after two warmups. It measured 30.4 / 33.1 ms on the preceding RC and 30.3 / 35.8 ms on the updated RC, reducing the gap seen in the separate startup series. The updated RC reaches the same latency targets as the preceding RC under this workload.

The separate candidate profile counted two Git subprocesses and zero fixture write opens on both empty and identical-event hooks. In the first profiled 1,000-record sample, known-task recovery and search each open 1,001 Markdown files. The default recovery path still scans the corpus. Note opens 901 Markdown files and holds its main lock for 345.2 ms. Handoff opens two Markdown files and holds its main lock for 17.0 ms. The measured stores contain zero bytes of derived cache files. On the shared-topic probe the candidate's default-budget JSON returns `ho-fixture` and three active records. The timing corpus uses one default user store per project, leaving cross-profile contention outside this measurement.

## Work performed by the baseline

- The first empty hook and the identical-event replay each return `{}`. Each rewrites `sessions.json`. The process audit counted 10 Git subprocesses for the first empty event and 5 for replay.
- At 1,000 records the first profiled `brief` and `search` each open 901 Markdown files. `note` opens 2,005 and holds its main store lock for 1,339.8 ms. `handoff` opens 1,913 and holds its main lock for 1,226.2 ms.
- At 1,000 records, the separately instrumented in-process medians are 1,092.0 ms for recovery, 561.7 ms for search, and 758.8 ms for a full legacy index build. These timings include file I/O and exclude CLI launch, imports, and Git. Each uses three samples. The index is 278,293 bytes in this fixture after the measured writes. The baseline has no batch CLI. The note and handoff timings include their eager full index rebuild.
- The stale and corrupt legacy `index.json` probes each return the externally edited record. The audit observes zero derived-cache reads in both cases. The legacy search reads canonical Markdown directly.
- In the separate shared-topic fixture, a 100-record default-budget JSON brief reports `handoff_status=matched` with `matched_handoff=null` and `active_records=[]`. At a 16,000-character budget the same fixture returns the handoff. The main performance workload uses independent topic keys and checks recovery of the expected handoff ID.
- The locally built offline `statelore-0.2.0-py3-none-any.whl` is 99,183 bytes. Over 30 repetitions, wheel installation takes 209.2 / 255.4 ms. Creating a venv, installing the wheel, and previewing and applying the project integration takes 914.5 / 1,047.4 ms combined. Each repeat creates its own venv, project, and temporary StateLore directories. These figures exclude source build and network transfer. The artifact includes the separate offline build time and wheel hash.

Python CPU and peak working-set measurements use Windows process counters and cover the Python subprocess only. The optional profile counts Python-level opens and directory enumerations. Native SQLite I/O lies outside these counters. Lock held times start after acquisition and end before release. The profile adds overhead and has its own series.

## Scan and index comparison

A separate in-process spike used the unchanged 0.2.0 source and compared guarded scanning, a compact JSON projection, and SQLite FTS5. Strict JSON and FTS5 paths opened and hashed the canonical files, including archived files, before query and recovery. At 1,000 records, guarded plain search took 909 ms, JSON with reconciliation took 644 ms, and FTS5 with reconciliation took 445 ms, with three search samples per strategy. At 10,000 records the corresponding single observations were 9,478 ms, 7,984 ms, and 6,427 ms. The median prepared FTS5 lookup alone took about 0.04 ms at 10,000 records over 30 samples. A prepared direct resume with a verified current handoff and related IDs took about 6.6 ms in the same experimental setup.

Both prototypes caught a same-size edit whose mtime was restored. FTS5 missed `metadata recon`, which baseline substring search returns. The spike evaluated selected fixture queries under warmed, uncontrolled OS caches. It did not qualify complete ranking parity, concurrent mutations, or direct recovery without a verified generation. The RC uses canonical scanning for strict search. Removing eager per-write index rebuild avoids a full canonical pass while preserving substring semantics. The prototype timings describe the cost of validating mutable inputs and have a separate scope from the release CLI table.

## Frozen retrieval quality

The [labelled fixture](../../benchmarks/fixtures/retrieval-holdout.json) contains 28 synthetic project records and 23 independently authored queries. The seed `20261203` fixes the fixture write order. The labels were frozen before running the differential evaluation. The evaluator serializes the store once through the 0.2.0 package and gives each source snapshot a separate copy. It calls the actual `build_brief` and `MemoryStore.search_records` APIs in separate subprocesses. The comparison covers baseline 0.2.0 and RC `93c8a5461a97af25e6f8938782e0edc77192d28f`. The [quality artifact](../../benchmarks/results/rc-retrieval-holdout.json) records source hashes and every ranked result. The per-query rankings and eligibility flags match the preceding RC run.

| API | Recall@5 baseline / RC | MRR@5 baseline / RC | Correct abstentions baseline / RC | Queries with ineligible hits baseline / RC |
| --- | ---: | ---: | ---: | ---: |
| `build_brief` | .889 / .889 | .778 / .917 | 3/5 / 3/5 | 0 / 0 |
| `MemoryStore.search_records` | .694 / .750 | .722 / .778 | 4/5 / 5/5 | 1 / 0 |

Recall@5 averages the share of labelled records found for each of the 18 positive queries. MRR@5 averages the reciprocal rank of the first labelled hit over those same queries, with zero for a miss. The five no-match labels count as correct abstentions when the API returns an empty record list. Ineligible hits include archived, retracted, or superseded records on these default retrieval paths.

The RC ranks the quota decision and the batch throughput negative result ahead of their companion records in the brief. Search matches the decomposed `Café` query and excludes the retracted spooler record. Both versions of the brief return unrelated active results for the retired Mercury query and the unsupported NTP/encryption combination. The corpus covers ordinary queries, record and technical IDs, Cyrillic, Unicode normalization, paraphrases, and distractors. These are author labels from a small synthetic corpus. Human relevance assessment, model grounding, and live agent behavior are outside this evaluation.

## Reproduce

Run from the repository root with the same Python and Git for each comparison. Use the measured commit's immutable archive as the source tree. Keep the 0.2.0 fixture serializer for every candidate run to obtain the same record hashes.

```powershell
$scratch = Join-Path ([IO.Path]::GetTempPath()) ('statelore-perf-' + [guid]::NewGuid().ToString('N'))
$baselineCommit = '5b16000709d942db57e03d76c6f6e4e979971e53'
New-Item -ItemType Directory -Path "$scratch/baseline" | Out-Null
git archive --format=tar --output "$scratch/baseline.tar" $baselineCommit
tar -xf "$scratch/baseline.tar" -C "$scratch/baseline"
py -3.12 -B benchmarks/rc_performance.py --src "$scratch/baseline/src" --commit $baselineCommit --scales 0 100 1000 --out "$scratch/baseline-small.json"
py -3.12 -B benchmarks/rc_performance.py --src "$scratch/baseline/src" --commit $baselineCommit --scales 10000 --ops unchanged_hook --out "$scratch/baseline-10k-hook.json"
py -3.12 -B benchmarks/rc_performance.py --src "$scratch/baseline/src" --commit $baselineCommit --scales 10000 --ops resume query note handoff --repetitions 5 --warmups 1 --out "$scratch/baseline-10k-heavy.json"
```

Repeat each command for a candidate archive with `--src` pointing to its `src` directory, `--commit` set to its full SHA, and `--fixture-src` pointing to the baseline archive's `src`. Use a distinct output path and compare the recorded fixture hashes. The runner verifies result shape and planted matches, then writes JSON without workspace paths or command output. An interrupted run can leave partial samples in the output JSON.

Use both archives to reproduce the retrieval evaluation.

```powershell
$candidateCommit = '93c8a5461a97af25e6f8938782e0edc77192d28f'
New-Item -ItemType Directory -Path "$scratch/candidate" | Out-Null
git archive --format=tar --output "$scratch/candidate.tar" $candidateCommit
tar -xf "$scratch/candidate.tar" -C "$scratch/candidate"
py -3.12 -B benchmarks/retrieval_holdout.py --baseline-src "$scratch/baseline/src" --candidate-src "$scratch/candidate/src" --out "$scratch/retrieval-holdout.json"
```

Run the separate baseline diagnosis for audit counters, in-process operations, and stale/corrupt probes.

```powershell
py -3.12 -B benchmarks/rc_performance.py --src "$scratch/baseline/src" --commit $baselineCommit --profile --probe-baseline-cache --scales 0 100 1000 --repetitions 3 --warmups 1 --out "$scratch/baseline-profile.json"
py -3.12 -B benchmarks/rc_performance.py --src "$scratch/baseline/src" --commit $baselineCommit --shared-topics --scales 100 --ops resume --repetitions 1 --warmups 0 --out "$scratch/shared-topics.json"
py -3.12 -B benchmarks/rc_performance.py --src "$scratch/candidate/src" --commit $candidateCommit --fixture-src "$scratch/baseline/src" --profile --skip-algorithm --scales 0 1000 --repetitions 3 --warmups 1 --out "$scratch/candidate-profile.json"
py -3.12 -B benchmarks/rc_performance.py --src "$scratch/candidate/src" --commit $candidateCommit --fixture-src "$scratch/baseline/src" --shared-topics --scales 100 --ops resume --repetitions 1 --warmups 0 --out "$scratch/candidate-shared-topics.json"
```

To repeat the offline installation series, build the wheel once with `uv build --offline --wheel` against the baseline archive. For each sample use `uv venv --offline` with the measured Python, `uv pip install --offline --python` on that venv's interpreter, and `statelore --format json install --scope project --targets generic,codex` in a fresh temporary project. Apply the plan in a second invocation with `--yes PLAN_ID`. Use an isolated `STATELORE_HOME` for every repeat and record the combined wall time of the four steps. Discard the first two samples before taking thirty measurements.
