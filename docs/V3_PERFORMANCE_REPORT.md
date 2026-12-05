# V3 performance report

## Measured SQLite component comparison

Baseline `6dcd514aab5ce671bae252ed832bf1a95a32cf84` versus implementation `8811f04ae22e5024f4a5253cbffde47e2b3ebc76`. Linux x86-64, Python 3.12.14, SQLite 3.53.1. Both runs use disposable WAL databases with 800 products, 800 customers and 150 recorded test sales. Each workload has five untimed warmups and 60 timed serial calls. Each call starts with a new request registry. Wall-clock timings include tool execution and database work. Fixture setup and the cancellation of benchmark-only draft approvals are outside the timed interval. Query counts use SQLite's statement trace callback. No Gemini, network, browser or Firestore timings are included.

| Workload | Baseline P50 / P95 / P99 ms | V3 P50 / P95 / P99 ms | SELECTs before → after |
|---|---:|---:|---:|
| Product by ID | 4.254 / 5.402 / 7.368 | 0.203 / 0.393 / 2.383 | 5 → 1 |
| Search product name | 4.092 / 5.936 / 22.470 | 1.830 / 4.194 / 5.410 | 5 → 1 |
| Search customer name | 4.405 / 6.997 / 11.598 | 1.210 / 1.723 / 6.100 | 5 → 1 |
| Customer purchase history | 8.804 / 12.366 / 16.255 | 1.403 / 1.781 / 2.031 | 10 → 2 |
| Recorded sales summary | 1.591 / 2.074 / 3.759 | 1.382 / 1.676 / 1.969 | 4 → 3 |
| Match eight invoice lines | 34.939 / 52.316 / 67.083 | 2.412 / 4.389 / 5.665 | 40 → 1 |
| Prepare a sale with resolved IDs | 3.015 / 4.039 / 209.955 | 3.272 / 4.375 / 5.190 | 4 → 4 |

The baseline sale P99 was an isolated long sample in a 60-call run. The unchanged SQLite approval algorithm and slightly higher V3 sale P95 do not support a sale preparation speed-up at this layer. The invoice result measures catalogue matching after extraction. The browser test verified zero additional dashboard reads after the fixture shortcut versus six requests on the baseline path by source inspection.

```sh
git worktree add --detach /tmp/hisaab-v3-baseline 6dcd514aab5ce671bae252ed832bf1a95a32cf84
python scripts/benchmark_interactive.py --source /tmp/hisaab-v3-baseline > /tmp/hisaab-baseline.json
python scripts/benchmark_interactive.py > /tmp/hisaab-v3.json
```

### Four-worker component comparison

The same database size and 60 samples per workload were used with four worker
threads. The workload runs each tool separately with at most four concurrent
invocations. Values are from this environment and include contention between
threads, local storage and the Python interpreter.

| Workload | Baseline P50 / P95 / P99 ms | V3 P50 / P95 / P99 ms |
|---|---:|---:|
| Product by ID | 69.442 / 132.364 / 153.506 | 0.958 / 2.801 / 3.317 |
| Search product name | 72.122 / 133.796 / 159.406 | 23.735 / 57.273 / 65.981 |
| Search customer name | 77.335 / 132.546 / 150.295 | 10.390 / 38.689 / 52.573 |
| Customer purchase history | 157.796 / 245.828 / 276.793 | 12.248 / 25.031 / 34.107 |
| Recorded sales summary | 11.680 / 36.785 / 50.783 | 17.257 / 40.988 / 44.798 |
| Match eight invoice lines | 562.722 / 769.859 / 840.767 | 23.244 / 92.506 / 129.109 |
| Prepare a sale with resolved IDs | 4.737 / 86.866 / 651.328 | 4.326 / 11.483 / 738.334 |

Run both benchmark commands with `--workers 4` to reproduce. The concurrent
summary P95 increased in this run, and the sale preparation P99 still exceeded
700 ms. The data support targeting read amplification. They do not establish a
stable write-latency improvement.

## Execution counts from source

These are operation counts or limits inferred from code. They exclude HTTP auth, quota, context, workflow and telemetry operations, provider retries, Firestore minimum query charges and index billing. Rows are variable with workload. A typical tool-using ADK interaction can require one call to choose the tool and one to form the reply. That is an expected protocol shape, with actual calls per request still unmeasured.

| Merchant workflow | Baseline critical path | V3 critical path |
|---|---|---|
| Inventory or balance | Live → typed ADK → optionally specialist → full snapshot for each lookup | Live or typed ADK → one search, index read plus matching document on an exact Firestore match. An ID read is one document. |
| Cash sale, credit sale, multi-product sale | Model resolves product/customer IDs with repeated lookups → prepare with serial authoritative Firestore reads | Model supplies names and original amounts in one business invocation → scoped resolution → one transactional batch of products/customer. Batching reduces round trips. It still reads each document. |
| Repayment or stock receipt | Name resolution, possibly specialist, then prepared movement | One name-based preparation followed by one transactional authoritative record read. |
| Purchase history | Customer lookup plus full snapshot for recent sales | Customer lookup plus bounded latest-100 sales query. |
| Business analytics and multi-domain | Coordinator can invoke several specialists, repeat catalogue scans and read unrelated data | ADK selects one or more bounded report tools. Firestore summary reads one totals document. Six exact typed shortcuts use zero models. |
| Multilingual Live | Gemini Live → one or more nested ADK workflows | Gemini Live → deterministic business functions. Downstream ADK calls are **zero**. |
| Invoice processing | Document provider + repeated catalogue snapshots, with optional semantic calls | Same extraction provider selection + narrow catalogue lookups. Invoice matching does not use embeddings. |

Baseline default ADK allowed up to 12 model calls and offered nine specialists. V3 default ADK allows four per typed request and has zero specialist delegates. Live's provider inference count and token/cost differences require the provider's usage reports. Operator and owner scopes are evaluated independently.

## Live verification

Run `python -m scripts.evaluate_cloud --manifest <consented-qa-manifest.json> --max-cases 100 --apply` only with authorized ADC and quota. This runner uses isolated SQLite fixture storage, no financial commits, and sequential recorded audio recognition plus typed ADK where applicable. Separate Live WebSocket trials are required for end-of-speech to first audio and draft.

The 3/5/10 s merchant-facing P95 targets, task success rate, token cost, real Firestore billed reads and P99 on merchant networks remain unverified. The environment had no Vertex project or application-default credential configuration for these measurements. See [remaining acceptance checks](V3_REMAINING_WORK.md).
