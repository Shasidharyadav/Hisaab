# Evaluation evidence

## Verified V3 integrated release

PR #21: https://github.com/Shasidharyadav/Hisaab/pull/21
Merged commit: `64c8cec3ccc71f0fbb24f8064228e78fc63c2d14`.

Post-merge workflows passed:
- Backend, Firestore emulator and container: https://github.com/Shasidharyadav/Hisaab/actions/runs/47501063134
- Android/iOS native: https://github.com/Shasidharyadav/Hisaab/actions/runs/47501063111
- Release audit: https://github.com/Shasidharyadav/Hisaab/actions/runs/47501063154
- Security checks: https://github.com/Shasidharyadav/Hisaab/actions/runs/47501063144

Source and regression coverage: [interactive workflows](../tests/test_interactive_workflows.py) checks direct Live tool execution, approval release, name resolution, model-free shortcuts and bounded budgets; [Firestore emulator tests](../tests/test_firestore.py) check atomic sale/stock/credit updates, retries of the same authorized draft, wrong-token/actor/tenant rejection and competing drafts. Emulator results are not production Firestore measurements.

## Measured local component comparison

[Full V3 performance report](../docs/V3_PERFORMANCE_REPORT.md): local SQLite product-by-ID P95 improved from **5.402 ms to 0.393 ms**, using 60 timed serial samples per revision, 800 products, 800 customers and 150 test sales. This measures tool and local database work only, not Gemini inference, audio, network, browser, Firestore or end-to-end voice latency. The report does not establish a general sale-preparation speedup.

## December 5, 2026 — real Developer API staging experiments (unmerged PR #24)

These were sequential GitHub-hosted tests using the user-authorized Gemini Developer API key, synthetic speech, and isolated SQLite. No Vertex AI billing was needed for these requests. Model quota/cost and deployment readiness are not established. Feature branch: [PR #24](https://github.com/Shasidharyadav/Hisaab/pull/24). Do not present these as merged V3 or production results.

| Probe | Observations |
|---|---|
| Initial Flash alias smoke | 66.0 s successful wall-clock request, including setup/cleanup |
| Initial ADK sale | 9.6 s; correct draft; no financial mutation |
| Repeated Flash alias text (n=3) | 29.899, 23.719, 46.687 s; median 29.899 s; mean 33.435 s; 3/3 success |
| Repeated Flash-Lite ADK sales (n=3) | 4.750 s and 12.511 s successful; median of successes 8.631 s; HTTP 503 at 5.730 s on remaining attempt; 2/3 success |
| Raw REST, no retries (one request per model) | Flash alias 13.519 s; Gemini 3.5 Flash-Lite 3.389 s; both HTTP 200 |
| Network and SDK overhead | DNS 1–26 ms; TLS established 21–37 ms; SDK init 40 ms; cleanup 0 ms |
| Flash SDK, retries disabled (n=2) | HTTP 504 at 23.178 s and 23.276 s; second reused client |
| Direct Gemini 3.8 Live text-to-audio (n=1, no tools) | handshake 184 ms; first audio 997 ms after sending text; complete 1.997 s after sending text |
| Actual app Live synthetic audio stock query | ready 233 ms; 1.967 s input speech; end sent at 2.244 s from test start; zero output bytes/transcription; timed out after 70.045 s; sale voice test skipped |

Evidence: [initial smoke](https://github.com/Shasidharyadav/Hisaab/actions/runs/47515208447), [repeated benchmark](https://github.com/Shasidharyadav/Hisaab/actions/runs/47515670331), [phase diagnostics](https://github.com/Shasidharyadav/Hisaab/actions/runs/47515943567).

A completed direct Live text-input trial is not a successful spoken workflow. Small samples are exploratory, not representative P95/P99; failed requests are excluded from successful-latency summaries and counted separately. Successful typed drafts matched ₹120 total, ₹100 cash, ₹20 credit, with no ledger changes before approval. The app's audio-input timeout is not attributed conclusively to a provider defect. The subsequent explicit manual speech-turn endpointing change passed both synthetic rechecks (below).

### Voice revalidation after manual endpointing

Feature commit `8caf35e99498282b97858d72a33039dce30e7a38`; [actual run](https://github.com/Shasidharyadav/Hisaab/actions/runs/47516802952), 2/2 synthetic English voice trials passed. Voice input streamed as PCM16/16 kHz through the real app bridge; no physical microphone or deployed browser was used. Timing after audio end is distinct from total trial wall clock.

| Operation | Stock lookup | Mixed-payment bill |
|---|---:|---:|
| Connection ready | 687 ms | 177 ms |
| Input audio duration | 1.967 s | 7.296 s |
| Audio end to first tool | 661.59 ms | 811.55 ms |
| Audio end to first response audio | 1,130.83 ms | 1,367.39 ms |
| Local tool work | 0.43 ms | 14.93 ms |
| Audio end to display-only preview | — | 827.08 ms |
| Audio end to approval-ready draft | — | 5,815.21 ms |
| Whole trial wall clock | 7.043 s | 13.432 s |

The synthetic mixed-payment draft matched ₹120 total, ₹100 cash and ₹20 credit; no preapproval financial mutation was observed. The previous stock-query trial timed out at 70.045 s. These are individual observations, not a general percentage improvement or P95 claim. This validates the candidate on these two inputs, not all voice workflows.

A seeded 19-case merchant benchmark was triggered in [this run](https://github.com/Shasidharyadav/Hisaab/actions/runs/47517213785). It exercises varied synthetic typed and spoken requests, approval/replay checks on disposable local SQLite, model-free shortcuts, invoice review and owner briefing. Results: **16/19 passed (84.2%)**, typed 12/12, spoken 4/6, document 0/1. Six simulated explicit approvals verified ledger changes and replay idempotency; local in-process approval commit took 1.97–2.49 ms. No unauthorized business mutation was observed in the tested cases. This does not establish device, deployed network, Firestore, production or load performance.

| Operation | Typed gateway latency | Spoken first audio after input end |
|---|---:|---:|
| Cash sale | 6.205 s | 1.971 s |
| Mixed-payment sale | 2.724 s | Failed required tool selection |
| Repayment | 2.834 s | Failed required tool selection |
| Restock | 2.112 s | 1.248 s |
| Stock lookup | 2.052 s | 1.750 s |
| Customer credit | 3.418 s | — |
| Purchase history | — | 1.075 s |
| Reorder suggestions | 2.814 s | — |
| Cash report | 3.231 s | — |
| Owner briefing | 2.601 s | — |
| Three deterministic shortcuts | 2.85–32.13 ms | — |
| Invoice review | HTTP 502 | — |

Successful cash-sale voice display preview 1.307 s, approval-ready draft 6.970 s; successful restock approval-ready draft 5.773 s. Single seeded case per operation/channel, no representative percentiles. Voice workflow records report zero downstream ADK model calls, not zero Gemini Live inference.

Candidate fixes in PR #24 refine explicit repayment and mixed-sale tool selection, shorten draft review narration, and use Developer API JSON Schema for strict invoice output while preserving local validation. The [targeted and full regression run](https://github.com/Shasidharyadav/Hisaab/actions/runs/47517825196) is pending. The invoice failure's exact exception was not captured in the baseline; schema incompatibility is a hypothesis, not a confirmed cause.

## Pending real measurements

| Metric | Status |
|---|---|
| Representative Gemini Live end-of-speech to useful first answer / approval-ready draft P50/P95 | Two synthetic rechecks above; representative percentiles not measured |
| Representative typed ADK latency and real Firestore latency; reads and billed cost | Small synthetic typed sample above; production not measured |
| Telugu/Hindi/English and code-switched accuracy; noise and task success | Not measured |
| Live cancellation/reconnect, unauthorized/duplicate write checks and physical devices | Not verified |
| Gemini Enterprise/managed provider invocation | Not verified |
| Actual billed cost per successful transaction | Not measured |

Use consented, labelled synthetic-shop QA utterances (100 if feasible). Record actual provider/model, sample counts, latency definitions, failures and authoritative ledger outcomes. Reconcile costs against unique committed transactions. See [evaluation guide](../docs/EVALUATION.md), [cloud capabilities](../docs/GOOGLE_CLOUD_CAPABILITIES.md) and [observability](../docs/OBSERVABILITY.md).
