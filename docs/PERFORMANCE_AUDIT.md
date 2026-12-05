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

Raw artifacts and logs are retained by GitHub Actions. Revised results verified below. Paid model latency, physical microphone/network, Firebase identity, sustained multi-instance load and real Firestore cost/latency still require authorized staging. No production fixes proposed until repeated evidence supports them.

## Verified revised run

[Run 47531776651](https://github.com/Shasidharyadav/Hisaab/actions/runs/47531776651), audit commit `382186bf950d22394f5ea042656f7e833ab4648d`, all five jobs passed. Runtime release `13f4a49eb418907eb006df8f9a04a5de1266e098` unchanged. 4,500/4,500 read requests passed content checks; no financial state changes. 300 samples per endpoint/concurrency, three seeded rounds.

| Clients | Summary P50/P95/P99 ms | Stock report P50/P95/P99 ms | State P50/P95/P99 ms |
|---:|---:|---:|---:|
| 1 | 2.991/3.263/3.701 | 4.195/5.185/8.948 | 30.416/33.105/46.432 |
| 5 | 26.437/36.204/55.905 | 10.160/39.822/69.114 | 382.243/409.274/424.974 |
| 10 | 59.649/78.589/92.392 | 22.505/90.750/193.839 | 1196.493/1263.641/1283.265 |
| 25 | 139.912/218.820/325.721 | 76.086/231.321/290.528 | 3285.560/3480.897/3608.949 |
| 50 | 272.248/412.923/479.940 | 125.503/331.227/421.950 | 5510.616/9569.054/9987.976 |

State P95 by round at 50 clients: 9236.766, 9778.091, 9534.671 ms. State body 294258 bytes. Serial phase P95 snapshot 4.788 ms, JSON encode 2.228 ms, decode 2.227 ms; not additive or sufficient to explain concurrent bottleneck. No improvement claim versus initial run (different data and runner).

| Tool, 1000 products/customers | P95 1 worker ms | P95 4 workers ms | P95 8 workers ms | P99 8 workers ms |
|---|---:|---:|---:|---:|
| get product | 0.216 | 1.423 | 3.185 | 4.157 |
| search products | 2.214 | 85.451 | 387.686 | 401.791 |
| search customers | 1.614 | 60.014 | 267.006 | 269.505 |
| customer history | 1.284 | 12.915 | 27.718 | 30.991 |
| summary | 1.337 | 16.662 | 44.856 | 48.608 |
| invoice match | 3.629 | 88.903 | 405.310 | 417.359 |
| prepare sale | 4.094 | 2.313 | 129.681 | 180.151 |

Storage 100 timed samples/cell. Revised matched 800-record V3 comparison baseline/current P95 ID 0.260/0.228, search products 2.646/1.862, summary 1.302/1.357, prepare 1.480/1.177 ms. No general speedup claim.

| ASGI write concurrency | Prepare P95 ms | Commit P95 ms | Replay P95 ms |
|---:|---:|---:|---:|
| 1 | 10.822 | 7.623 | 1.723 |
| 5 | 108.036 | 83.418 | 11.361 |
| 10 | 332.119 | 133.347 | 36.208 |
| 25 | 1550.311 | 37.646 | 82.055 |
| 50 | 2469.191 | 159.206 | 111.618 |

500 independent sales and 4 competing-stock winners: 504 unique commits, 590 valid receipt replays (500+90), 86 expected conflicts (4+9+24+49), 8 invalid approvals rejected plus cancelled and expired drafts rejected. Final sale count 504 and total 100296 paise. All asserted invariants passed. Per-step n=100; ASGI timings exclude network and model. Safety job 59 passed, 5 emulator-dependent skipped; emulator job 21 passed, including the previously skipped variants, with some overlapping test cases. Not 80 distinct tests.

Priority: profile full-state query, row materialization and serialization under load, evaluate bounded pagination/incremental retrieval, preserve tenant isolation and fresh stock/balance. Investigate catalogue scans and SQLite write-lock contention. Repeat with matched candidate/base, same data, runner class and test schedule. Do not extrapolate SQLite or loopback results to real Firestore or Gemini. Real provider history remains in [submission evidence](../submission/EVALUATION_RESULTS.md); original speech challenge 1/3, natural 20/20. Production Vertex, actual device, paid concurrent traffic and sustained tests pending.
