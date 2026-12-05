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


## Phase 1 follow-up candidate

First V2 run [47539047169](https://github.com/Shasidharyadav/Hisaab/actions/runs/47539047169) passed all assertions. At 100k historical sales, mean of two per-trial P95s: summary 966.651 -> 234.711 ms; recent sales 136.331 -> 0.617 ms. Mixed DELETE-mode throughput at 50 workers fell from 61.81 to 58.015 operations/s; WAL-mode throughput from 31.71 to 23.81. Mixed latency regressions are not accepted as an overall win.

This follow-up installs local history totals in an atomic migration, maintained by INSERT/UPDATE/DELETE triggers on the sale and movement tables. Decimal integer text plus an exact addition function avoids overflow and REAL rounding; historical data is validated at migration, and malformed money is rejected at write time. Summary reads no longer scan historical rows. Customer balances and low stock remain authoritative current-table reads. Existing product/casefold and history indexes remain. Direct internal snapshots are bounded to two per Store instance. No changes to journal mode, financial approvals, or Firestore. Before upgrading, back up with the app stopped. Old versions must not write to the migrated database: they do not register the new trigger function. Use the backup for downgrade. External writes must use the same registered functions; do not use REPLACE or disable triggers to alter financial data. Test atomic migration, rollback, replay and source totals against a fresh scan. Actual performance remains pending the matched rerun.
