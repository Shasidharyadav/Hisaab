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

## Pending real measurements

| Metric | Status |
|---|---|
| Gemini Live end-of-speech to useful first answer / approval-ready draft P50/P95 | Not measured |
| Typed ADK and real Firestore latency; reads and billed cost | Not measured |
| Telugu/Hindi/English and code-switched accuracy; noise and task success | Not measured |
| Live cancellation/reconnect, unauthorized/duplicate write checks and physical devices | Not verified |
| Gemini Enterprise/managed provider invocation | Not verified |
| Actual billed cost per successful transaction | Not measured |

Use consented, labelled synthetic-shop QA utterances (100 if feasible). Record actual provider/model, sample counts, latency definitions, failures and authoritative ledger outcomes. Reconcile costs against unique committed transactions. See [evaluation guide](../docs/EVALUATION.md), [cloud capabilities](../docs/GOOGLE_CLOUD_CAPABILITIES.md) and [observability](../docs/OBSERVABILITY.md).
