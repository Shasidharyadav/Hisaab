# Evaluation evidence

## Verified integrated release

PR #12: https://github.com/Shasidharyadav/Hisaab/pull/12
Merged commit: `a9d286e12721933267e0b423fdab5ab8b99817b7`.

All six PR CI jobs passed:
- Android build/tests and iOS simulator build/tests: https://github.com/Shasidharyadav/Hisaab/actions/runs/47338312297
- Flutter widget screenshot preview: https://github.com/Shasidharyadav/Hisaab/actions/runs/47338312206
- Backend, Firestore emulator and container checks: https://github.com/Shasidharyadav/Hisaab/actions/runs/47338312269

These are CI outcomes, not live cloud benchmark results.

## Pending real measurements

| Metric | Status |
|---|---|
| Gemini Live end-to-first-audio P50/P95 | Not measured |
| End-to-draft P50/P95 | Not measured |
| Telugu/Hindi/English and code-switched accuracy | Not measured |
| Noise resilience and task success | Not measured |
| Unauthorized/duplicate writes during live benchmark | Not measured |
| Actual billed cost per successful transaction | Not measured |

Use at least 100 consented, labelled QA utterances if feasible; separate languages, noise conditions and task types. Record actual provider/model, sample count and latency definitions. Check authoritative transaction outcomes. Reconcile actual billing against unique successful commits. Do not invent metrics.

See [evaluation guide](../docs/EVALUATION.md), [cloud capabilities](../docs/GOOGLE_CLOUD_CAPABILITIES.md) and [observability](../docs/OBSERVABILITY.md).
