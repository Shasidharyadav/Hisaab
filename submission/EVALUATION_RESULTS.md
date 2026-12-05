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

A completed direct Live text-input trial is not a successful spoken workflow. Small samples are exploratory, not representative P95/P99; failed requests are excluded from successful-latency summaries and counted separately. Successful typed drafts matched ₹120 total, ₹100 cash, ₹20 credit, with no ledger changes before approval. The app's audio-input timeout is not attributed conclusively to a provider defect. The candidate manual speech-turn endpointing implementation in PR #24 is awaiting real recheck; no improvement is claimed.

## Pending real measurements

| Metric | Status |
|---|---|
| Gemini Live end-of-speech to useful first answer / approval-ready draft P50/P95 | Not measured |
| Representative typed ADK latency and real Firestore latency; reads and billed cost | Small synthetic typed sample above; production not measured |
| Telugu/Hindi/English and code-switched accuracy; noise and task success | Not measured |
| Live cancellation/reconnect, unauthorized/duplicate write checks and physical devices | Not verified |
| Gemini Enterprise/managed provider invocation | Not verified |
| Actual billed cost per successful transaction | Not measured |

Use consented, labelled synthetic-shop QA utterances (100 if feasible). Record actual provider/model, sample counts, latency definitions, failures and authoritative ledger outcomes. Reconcile costs against unique committed transactions. See [evaluation guide](../docs/EVALUATION.md), [cloud capabilities](../docs/GOOGLE_CLOUD_CAPABILITIES.md) and [observability](../docs/OBSERVABILITY.md).
