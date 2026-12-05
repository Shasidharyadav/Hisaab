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


### Follow-up benchmark evidence

[Run 47539757391](https://github.com/Shasidharyadav/Hisaab/actions/runs/47539757391), candidate `b89a1e3`, original integrated baseline `babc9f4`. Both jobs passed. Mean of two P95 values (ms); compare within this run only:

| Historical sales | Summary baseline | Summary candidate | Recent baseline | Recent candidate |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 8.9955 | 0.482 | 3.4725 | 1.120 |
| 10,000 | 94.460 | 0.485 | 21.556 | 1.141 |
| 100,000 | 1184.703 | 0.478 | 198.1395 | 1.1385 |

| DELETE-mode workers | Mixed P95 baseline | Mixed P95 candidate | Throughput baseline (ops/s) | Throughput candidate |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 8.5705 | 4.9625 | 219.255 | 479.235 |
| 10 | 315.2495 | 96.7185 | 98.835 | 330.365 |
| 25 | 1482.611 | 333.021 | 75.760 | 280.760 |
| 50 | 2597.0245 | 585.5395 | 68.640 | 223.470 |

At 50 workers, sale operation P95 (prepare + commit + replay) 2710.812 -> 695.4945 ms; summary P95 2222.434 -> 311.4725 ms. WAL experiment at 50 workers: mixed P95 5207.6965 -> 349.4165 ms, throughput 31.985 -> 339.49 ops/s. Journal mode remains unchanged in app; sustained WAL durability, checkpoint growth and operational tradeoffs are not validated. All asserted financial invariants passed; direct storage workload includes queued snapshot admission, not HTTP or cloud.

### Automated performance gate

Relevant PRs into develop/main now compare their base revision and candidate on the same runner, with two alternating-order trials, synthetic disposable data, and no model calls. Historical summary/recent P95 and overall mixed DELETE workload P95 must remain within 25% or 2 ms (whichever allows more noise); throughput must remain at least 85% of baseline (exception for sub-2ms P95). All correctness assertions must pass. WAL and per-operation mixed distributions are diagnostics; inspect those before acceptance even if the overall gate passes. These are provisional regression tolerances, not SLOs. The workflow fails when thresholds fail, but adding it to required branch protection is a separate repository admin decision. No global protection settings are changed.
