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

## December 5, 2026 — real Developer API staging experiments (subsequently merged in PR #24)

These were sequential GitHub-hosted tests using the user-authorized Gemini Developer API key, synthetic speech, and isolated SQLite. No Vertex AI billing was needed for these requests. Model quota/cost and deployment readiness are not established. Feature branch: [PR #24](https://github.com/Shasidharyadav/Hisaab/pull/24). PR #24 subsequently merged; these historical measurements apply to the tested feature commits, not the current merged head or production.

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

Candidate fixes in PR #24 refine explicit repayment and mixed-sale tool selection, shorten draft review narration, and use Developer API JSON Schema for strict invoice output while preserving local validation. The [targeted and full regression run](https://github.com/Shasidharyadav/Hisaab/actions/runs/47517825196) passed invoice extraction twice (gateway latency 3.334 s and 2.650 s) but passed only 16/19 in the full cohort (12/12 typed, 3/6 voice, 1/1 document). Transcripts showed customer names omitted or misrecognized and a quantity/name concatenated as 43 kg instead of the intended 3 kg. Six verified simulated commits; no preapproval business mutation observed. The original invoice exception was not captured, so schema incompatibility remains a plausible cause rather than a confirmed diagnosis.

### Latest natural-phrasing and original challenge cohorts

[Real provider benchmark](https://github.com/Shasidharyadav/Hisaab/actions/runs/47518349023), feature commit `5c56789378a55fc04fa834917cc53439712ad2d6`, seed 20261205, serial synthetic requests in disposable SQLite with in-process gateway/Live bridge. The natural cohort changes the synthetic name and phrasing and uses a slower synthesized speech rate; it does not fix the provider's speech recognition by itself. Natural cohort: **20/20** (12/12 typed, 7/7 spoken including no-draft safety, 1/1 document); original challenge: **1/3**, repayment and mixed-payment sale still failed. Combined descriptive count 21/23, not a representative population estimate. The challenge step is explicitly non-blocking, so the green workflow is not evidence that all 23 passed. Eight explicit simulated approvals in the natural cohort verified ledger changes and replay idempotency. No unauthorized business mutations observed. The unknown-customer case established no draft/no mutation despite a misrecognized name, not that the name was correctly transcribed.

| Operation | Typed workflow | Spoken first audio | Spoken display preview | Spoken approval-ready draft |
|---|---:|---:|---:|---:|
| Cash sale | 5.257 s | 1.138 s | 0.667 s | 3.450 s |
| Mixed-payment sale | 4.438 s | 1.370 s | 0.896 s | 3.369 s |
| Repayment | 3.585 s | 1.211 s | — | 4.764 s |
| Restock | 4.049 s | 1.347 s | — | 3.860 s |
| Stock lookup | 2.458 s | 1.294 s | — | — |
| Customer credit | 3.280 s | — | — | — |
| Purchase history | — | 1.328 s | — | — |
| Reorder suggestions | 3.022 s | — | — | — |
| Cash report | 4.874 s | — | — | — |
| Owner briefing | 2.724 s | — | — | — |
| Three deterministic shortcuts | 4.38–32.08 ms | — | — | — |
| Invoice review | 3.507 s total (3.460 s gateway) | — | — | — |

Voice phase times start at input end and exclude speaking duration. Full successful voice trial wall clock 6.529–13.828 s, median 9.521 s, including input and fixture-independent synthesis overhead. Typed median 3.151 s across 12 cases including shortcuts. Local simulated approval commit 2.93–3.40 ms, duplicate replay 1.76–2.09 ms; these are not deployed HTTP or production Firestore timings. No P95 or generalized reliability claim from single cases.

## Pending real measurements

| Metric | Status |
|---|---|
| Representative Gemini Live end-of-speech to useful first answer / approval-ready draft P50/P95 | Synthetic cohorts above; representative percentiles not measured |
| Representative typed ADK latency and real Firestore latency; reads and billed cost | Small synthetic typed sample above; production not measured |
| Telugu/Hindi/English and code-switched accuracy; noise and task success | Not measured |
| Live cancellation/reconnect and physical devices | Automated cancellation regressions passed in PR #23; live/device validation pending |
| Gemini Enterprise/managed provider invocation | Not verified |
| Actual billed cost per successful transaction | Not measured |

Use consented, labelled synthetic-shop QA utterances (100 if feasible). Record actual provider/model, sample counts, latency definitions, failures and authoritative ledger outcomes. Reconcile costs against unique committed transactions. See [evaluation guide](../docs/EVALUATION.md), [cloud capabilities](../docs/GOOGLE_CLOUD_CAPABILITIES.md) and [observability](../docs/OBSERVABILITY.md).

## Voice recovery integration

[PR #23](https://github.com/Shasidharyadav/Hisaab/pull/23) merged into develop at `79d91976838daff0cecd250b414b547013547794` after all five PR workflows passed: [CI](https://github.com/Shasidharyadav/Hisaab/actions/runs/47526254560), [native mobile](https://github.com/Shasidharyadav/Hisaab/actions/runs/47526254532), [UI preview](https://github.com/Shasidharyadav/Hisaab/actions/runs/47526254539), [security](https://github.com/Shasidharyadav/Hisaab/actions/runs/47526254643), [release audit](https://github.com/Shasidharyadav/Hisaab/actions/runs/47526254551). Includes 20-second recovery deadline and unpublished draft cleanup. No live test of this merged revision or real Vertex deployment is claimed.
