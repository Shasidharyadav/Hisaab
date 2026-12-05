# Performance audit (December 5, 2026)

Release tested: `13f4a49eb418907eb006df8f9a04a5de1266e098`. Initial [audit run](https://github.com/Shasidharyadav/Hisaab/actions/runs/47531232387) passed all three jobs: 1,500/1,500 HTTP responses met original success checks; 59 local regressions passed, 5 Firestore-dependent tests skipped. Zero financial changes in the read-only HTTP workload. This is not a deployment, load-capacity certification or a live Gemini benchmark.

## Original observations (P95 ms)

| concurrent clients | summary | model-free stock report | full state |
|---:|---:|---:|---:|
| 1 | 2.592 | 6.123 | 32.530 |
| 5 | 13.993 | 39.698 | 437.781 |
| 10 | 36.152 | 99.913 | 1492.020 |
| 25 | 129.823 | 227.882 | 4172.395 |
| 50 | 231.444 | 399.231 | 11940.827 |

One Uvicorn worker, loopback HTTP, 1,000 products/customers, no sales, 100 measured requests per cell. Client timing starts after semaphore acquisition, includes response JSON decoding, not externally queued wait. Successful requests are separate from all-attempts latency; P99 with n=100 is unstable. Read-only endpoint traffic is not a merchant-session workload. Full-state serialization/contention is a hypothesis, not isolated root cause.

Storage matrix: 100 and 1,000 products/customers, 150 sales, 100 samples per operation, 1/4/8 workers. At 1,000 records, single/eight-worker P95 ms: ID lookup 0.149/2.063; product search 1.636/252.286; customer search 1.205/175.896; history 0.891/19.145; summary 0.935/27.613; prepare 1.102/104.504; invoice matching 2.488/257.562. Timings are instrumented tool execution excluding registry construction and draft cleanup. SELECT counts are statements, not rows or billed reads. SQLite intentionally falls back to casefolded catalogue search, so exact-name tests are not indexed production Firestore tests.

Matched comparison used the already-optimized V3 commit 64c8cec3, not pre-V3; no major speedup claim. Baseline/current single-worker P95 product-by-ID 0.137/0.155 ms; summary 0.936/0.927 ms; prepare 1.124/1.161 ms. Small variation on one runner is not evidence of regression or speedup.

## Revised audit
- Use matching 150-sale history for HTTP and tool fixtures; repeat three seeded randomized workload rounds (4,500 timed read requests). Validate full expected response, summary, exact report and zero changes to financial records/totals. Capture raw per-attempt samples, byte counts, response-download vs parse-inclusive timing, pooled percentiles and per-round P95.
- Separate serial snapshot/encode/decode phase estimates from concurrent HTTP. They cannot establish causality under concurrency.
- Add in-process transaction workload: 500 independent sales, 4 competing-stock races, same-draft replay, wrong-token/false-approval rejection, cancellation and expiry. Measure prepare/commit/replay separately; expected 409 conflicts are not infrastructure failures.
- Run Firestore emulator invariant suite separately; no cloud billing or credentials. Distinguish emulator from production.
- Correct shell pipeline failure handling. Keep provider calls and production data out of audit.

Raw artifacts and logs are retained by GitHub Actions. Revised results pending; do not treat planned sample counts as passed. Paid model latency, physical microphone/network, Firebase identity, sustained multi-instance load and real Firestore cost/latency still require authorized staging. No production fixes proposed until repeated evidence supports them.
