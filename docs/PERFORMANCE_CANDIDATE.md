# Measured performance candidate

This candidate follows the repeated audit (run 47531776651), not an architecture rewrite.

- SQLite expression indexes use the existing Python Unicode casefold rule. Each application connection registers the deterministic SQL function; startup adds indexes to existing SQLite databases without rewriting records. Existing casefold collisions remain ambiguous (nonunique indexes, fall back to full matching). Partial matching and Firestore behavior are unchanged. External SQLite tools that insert/update indexed names must register the same function; use application APIs for writes. Back up a local DB with the app stopped before migration. If a Python upgrade changes Unicode casefold semantics, rebuild the expression indexes before use.
- The authenticated /api/state response uses JSONResponse in its existing synchronous handler to avoid a redundant generic conversion. Both storage adapters provide plain JSON-compatible dictionaries. Full response, no-store, access rules and public client contract remain unchanged.
- No transaction policy, approval, token, stock/credit, provider, or deployment changes. SQLite write contention and production cloud behavior remain unoptimized/unverified pending matched measurements.
- Candidate benchmark compares release 13f4a49 with the feature branch on the same runner for each workload, using the verified audit harness, identical data and concurrency. Baseline always runs first; order/runner noise may influence results. Storage, real loopback HTTP and in-process write results are distinct. No performance gain is asserted until evidence is available.


## Matched results — 2026-12-05 (first pass)

Evidence: [matched audit run 47534333616](https://github.com/Shasidharyadav/Hisaab/actions/runs/47534333616). Baseline `13f4a49`, candidate `58c44fc`; same job/runner per workload; baseline first. The results below are historical measurements, not targets or cloud guarantees.

### Loopback HTTP

Three rounds of 100 requests per endpoint and concurrency (1, 5, 10, 25, 50). Each revision passed 4,500/4,500 validated requests across state, summary and model-free stock; 9,000 total. Median of the three per-round P95s in milliseconds (not a pooled P95):

| Clients | State baseline | State candidate | Reduction |
| ---: | ---: | ---: | ---: |
| 1 | 41.562 | 15.046 | 63.8% |
| 5 | 460.668 | 321.347 | 30.2% |
| 10 | 1582.372 | 1296.010 | 18.1% |
| 25 | 4546.039 | 3736.066 | 17.8% |
| 50 | 12287.417 | 10738.583 | 12.6% |

At 50 clients, state throughput (median of round rates) rose from 5.79 to 6.90 requests/s; response sizes were 294239 and 294261 bytes, respectively (not byte-identical fixtures). State remains a bottleneck; the serialization change is insufficient at high concurrency. At 50 clients, summary P95 was 595.053 -> 620.606 ms and model-free stock 382.287 -> 392.097 ms; neither is demonstrated to improve. Model-free stock at 5 clients was 29.916 -> 41.462 ms. No claim of across-the-board improvement.

### SQLite direct storage/tool calls

1,000 catalogue records, 100 repeats, 8 workers; P95 in ms:

| Workload | Baseline | Candidate |
| --- | ---: | ---: |
| Product lookup | 4.400 | 4.843 |
| Exact product search | 489.232 | 4.169 |
| Exact customer search | 342.586 | 4.036 |
| Customer history | 38.234 | 38.007 |
| Summary | 52.965 | 53.765 |
| Invoice review | 516.442 | 16.664 |
| Prepare sale | 105.361 | 55.024 |

These are local tool/storage timings, not HTTP or AI model timings.

### Financial writes (in-process ASGI + SQLite)

Both revisions passed all audit invariants: 504 unique sales each, exact stock and accounting totals, expected competing-draft conflicts, idempotent receipt replays, rejected wrong-token/unapproved/cancelled/expired requests. However, write timing is mixed:

| Clients | Prepare P95 baseline | Prepare candidate | Commit P95 baseline | Commit candidate |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 3.736 | 3.353 | 4.675 | 4.371 |
| 5 | 82.953 | 86.914 | 39.318 | 84.088 |
| 10 | 233.828 | 440.855 | 82.769 | 84.039 |
| 25 | 1352.835 | 1554.388 | 132.789 | 84.143 |
| 50 | 1573.427 | 1568.950 | 167.686 | 219.212 |

Units: ms. No write-latency improvement is established. The 5-client commit and 10-client preparation increases require a repeat rather than attribution to the index migration from a single run. The audit now repeats four fresh-database matched write pairs with alternating execution order. Review all repeated results and invariants before accepting runtime changes; do not hide regressions or use timing as a substitute for correctness.

### Remaining validation

- Repeat write measurements; quantify median and spread of paired P95 values and investigate reproducible regressions.
- Profile state retrieval and serialization under contention; test bounded read concurrency or smaller opt-in responses without stale records, tenant leakage or breaking the existing response schema.
- Keep cloud/Firestore deployment latency and live multilingual voice evaluation separate. No paid-provider calls were made by these audits.


## Repeated matched financial benchmarks

[Run 47535440471](https://github.com/Shasidharyadav/Hisaab/actions/runs/47535440471), four alternating-order pairs, fresh databases, 4,032 unique approved sales across eight trials. All financial invariants passed. Median of four P95 measurements (ms), not pooled P95:

| Clients | Prepare baseline | Prepare candidate | Commit baseline | Commit candidate | Replay baseline | Replay candidate |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 3.668 | 3.481 | 4.037 | 3.976 | 2.238 | 2.226 |
| 5 | 71.125 | 108.605 | 83.725 | 37.922 | 22.454 | 46.645 |
| 10 | 241.594 | 262.664 | 96.546 | 50.817 | 47.223 | 58.803 |
| 25 | 1556.898 | 1650.365 | 133.121 | 110.618 | 81.903 | 71.187 |
| 50 | 1524.209 | 1523.038 | 268.441 | 242.112 | 155.083 | 167.784 |

The initial commit regression did not persist in the repeated median, but preparation at 5 clients and replay at 5/10 clients remain worse; variation is substantial. Do not claim all write timings improved.

## Follow-up local contention candidate (pending validation)

- Limit local full-dashboard reads to two concurrent worker operations per async runtime; queued requests wait asynchronously. No response caching, schema or auth changes; Firestore stays on the standard worker pool.
- Fetch the five dashboard collections within one SQLite read transaction, then decode outside the database connection. This avoids mixed-transaction snapshots while minimizing Python work during the read lock.
- Return authenticated, already-committed immutable sale receipts via a read-only query, while still re-reading and checking tokens, expiration, entity versions and policy under the writer transaction for all pending drafts. Generate draft identifiers/tokens and encode the request before reserving the writer.
- Existing schema migration, financial policy, approval, tenant boundaries and cloud behavior remain unchanged. No speed improvement is asserted until the new candidate completes the matched audit and CI; the limiter of two is an experimental choice, not a production tuning result.
