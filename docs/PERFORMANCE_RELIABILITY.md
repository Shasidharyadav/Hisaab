# Reliability, cloud and offline AI performance

This suite is the next performance initiative after PR #37. It has no production credentials or remote traffic targets. Candidate runtime changes:
- Firestore draft/receipt reads share one transactional batch RPC, preserving actor checks and transaction retry behavior. This reduces RPC count, not the number of documents billed as reads. Restocks no longer read/write unchanged monetary totals. Emulator tests exercise parallel shops, cross-shop receipt rejection and the no-totals restock path.
- The PWA opts out of duplicate low-stock summary reads and derives that list from the catalogue it already downloaded. The existing summary endpoint still includes low stock by default. Authentication and no-store remain mandatory. Actual Firestore savings depend on catalogue size and refresh frequency.
- Exact read-only Telugu, Hindi, and Romanized code-switched phrases use one deterministic report tool with localized output and zero provider calls. No fuzzy matching, write shortcut, general language-understanding, or speech recognition claim. Tests reject compound/mutating phrases and verify totals and no financial changes.

## Running the offline suite

Use the same supported Python and requirements as local CI:
```sh
python -m scripts.reliability_audit --profile capacity --max-clients 1000 --output reliability-results/capacity.json
python -m scripts.reliability_audit --profile chaos --output reliability-results/chaos.json
python -m scripts.reliability_audit --profile soak --soak-seconds 45 --output reliability-results/soak.json
python -m pytest -q tests/test_multilingual_reports.py tests/test_security.py
```
Capacity uses a 1,000-item/customer fixture, up to 1,000 simultaneous logical tasks but only 128 in-flight requests to bound resource usage; queue and HTTP timing are separate. A separate profile mirrors the configured 40-connection admission limit and counts HTTP 503 as overload, not success. Recovery must succeed. Direct SQLite and loopback are not cloud/tenant capacity. Payload gzip size/encoding is an experiment only; no new compression on authenticated endpoints. The short soak samples Linux server RSS and records aggregate timing/error counts. It is not proof of absence of leaks; a separately run 6-hour soak can use --soak-seconds 21600. The chaos test discards a committed receipt and kills/restarts the gateway before retry, verifies no duplicate, and exercises invalid authorization. It is not a simulated power failure during commit. Browser tests use a fresh Chromium mobile viewport with a throttled profile and network reconnect; not a physical phone. Local container profile measures build duration, image size, and time to health, not Cloud Run startup. All results are initially pending CI.

## Authorized staging acceptance (not executed)

Before any real-provider or deployed load, require a separate synthetic staging shop/project, approved billing and concurrency limits, scoped identity, verified no production data and a kill switch. Do not deploy from this branch merely for benchmarks.

| Phase | Evidence to capture |
| --- | --- |
| Firestore | Actual per-path document reads/writes, transaction retries and P50/P95/P99; emulator behavior separately |
| Cloud Run | Real cold versus warm starts, instance concurrency, CPU/memory, 503 and saturation; sustained mixed workload |
| AI / voice | Held-out consented multilingual audio, natural noise, code-switch, exact entities/amounts and task outcome, no unauthorized commits; separate end-of-speech to first audio/draft and user approval |
| Costs | Billing export attributed to staging runs, token/audio usage, retries, Firestore, Cloud Run, networking; total cost / attempts and successful tasks |
| Network / resilience | Physical Android/iOS slow network, disconnect mid-turn, resume, cancellation, no duplicate writes |
| Security | Actor/tenant isolation, IAM, quota exhaustion, restore, deployment review |

Existing scripts/evaluate_cloud.py and merchant_benchmark.py support bounded provider trials; do not pass --apply or enable provider workflows without an authorized project and explicit test spend. The budget and staging URL are not supplied here. No actual paid inference, cloud deployment, live microphone results or prices are asserted.
