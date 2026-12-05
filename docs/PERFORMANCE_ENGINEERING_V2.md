# Performance engineering V2

Baseline: `babc9f472aa7c07c4fc46de6070095820d514b3e` (develop after PR #37). Keep release PR #38 independent. All test data is disposable and no provider credentials or live customer data are used.

## Phase 1: historical growth and mixed transactions

Candidate changes:
- Add indexes on sale and movement creation times for bounded recent-history queries; existing rows are unchanged. Test startup migration and query plans.
- Extract only required monetary scalars for SQLite summary; accumulate exact Python integers and fail on noninteger persisted amounts. Read totals and low-stock records from one read transaction. No maintained aggregate or new accounting policy.
- WAL is an experiment in the isolated benchmark fixture only. The application does not change the default journal mode or durability settings.

Evidence plan: compare 1k/10k/100k synthetic sale history (20 timed samples per operation) and 200 mixed direct-storage operations (60 prepare/commit/replay sales, 60 summaries, 30 snapshots, 50 exact searches) at 1/10/25/50 workers with DELETE and WAL journal modes. Two matched trials in opposite order per workload, identical harness and fresh databases. The historical fixture uses a genuine receipt shape but bulk-generated historical rows; no claim about real write throughput from that fixture. Mixed workload validates cash and exact stock counts after approved transactions. P95 and P99 from small samples are unstable, especially the 20-sample history cases; use paired results and avoid universal claims. Direct-storage timing is not HTTP or production latency. Compare observed write overhead before accepting added indexes. Do not merge candidate on correctness failure or meaningful unexplained regressions.

## Remaining phases
- Scale catalogue fixtures and HTTP load to 100/250/500 clients with bounded resources, error and queue-time measurements.
- Add client payload/network and frontend rendering profiles; retain current API compatibility.
- Emulator tenant-isolation, read amplification and sustained concurrency; emulator results are not cloud cost.
- AI/voice offline evaluation first; separately authorized live staging and spending limits for Gemini, Firestore and Cloud Run.
- Soak, memory growth, failure recovery, cold starts, deployment size and reproducible CI thresholds.
