# Hisaab Google Cloud capability expansion

All additional paid providers are disabled by default. No cloud resources were created by this change. Use the authorized hackathon project, ADC, IAM roles restricted to the services actually needed, and verified regional model/processor availability. Billing alerts are not a hard cap; configure project quotas and monitor actual usage. Do not enable every service just because credits are available.

## Activation matrix

| Feature | Provisioning | App/gateway |
|---|---|---|
| Chirp 3 | Enable speech.googleapis.com; verify synchronous chirp_3 in selected region; grant Speech client role | HISAAB_SPEECH_ENABLED=1, HISAAB_SPEECH_LOCATION=us (choose supported region). Explicit Record & review transcript control in Flutter/PWA. 30s mono PCM16, one STT call, per-shop 30/day cap. |
| Cloud Text-to-Speech | Enable texttospeech.googleapis.com; verify available voices/languages | HISAAB_TTS_ENABLED=1. User-triggered Read latest reply, English/Telugu/Hindi selection, 1000 chars, 30/day cap. Not automatic translation of the response. |
| Document AI | Enable documentai.googleapis.com; create an invoice processor and verify regional/language support | HISAAB_DOCUMENT_AI_ENABLED=1 and HISAAB_INVOICE_PROCESSOR=projects/.../locations/.../processors/... . JPEG/PNG invoice parser; actual fields only, review against source, match catalogue; no stock mutation. |
| Vision | Enable vision.googleapis.com | HISAAB_VISION_ENABLED=1. Optional OCR evidence to Gemini on its document path; costs an extra OCR call. No silent retries. |
| Gemini embeddings + Firestore vector search | Vertex model access, Firestore vector index | HISAAB_SEMANTIC_ENABLED=1. Operator indexes actual catalogue product names only; at most 20 queries/shop/day and one per workflow on lexical miss. Suggestions cannot prepare a sale or restock in the same workflow. Customer identity search remains exact/substring. |
| Cloud Scheduler | Create a Cloud Run Job and scheduled trigger | Existing scripts.run_proactive for one explicitly authorized shop, daily claim, read-only. |
| Cloud Tasks | Separate IAM-protected Cloud Run worker, queue, invoker identity | Optional private app.task_worker:app, fixed shop and verified OIDC. Never deploy worker publicly. Duplicate daily task name and Firestore claim. |
| FCM | Configure Firebase Android/iOS applications; enable FCM; iOS APNs and signing | HISAAB_NOTIFICATIONS_ENABLED=1; Flutter opt-in, verified owner membership, expiring tokens, generic notification only. No web push yet. |
| Evaluation | Authorized model project, consented test audio + QA manifest, optional Vertex EvalTask SDK | Explicit operator run, no production records, no fabricated results. |

## Deployment and cost controls

Build with requirements-cloud.txt. Enable only the required Google APIs, set flags in .env.example, and deploy via the existing Cloud Run guide. A missing or failing optional provider returns an error rather than silently invoking a second paid model. Store quotas are per-shop, not a guaranteed total dollar cap; provider token usage and elapsed times are recorded without saving raw audio or images. Configure API quotas and budget alerts before enabling services. The document route uses its existing text quota.

### Vector index

Create a collection-scope vector index on collection product_vectors and field embedding with dimension 768 (flat); see https://cloud.google.com/firestore/docs/vector-search . Use a region supporting gemini-embedding-001. Run from repo root:
```sh
python -m scripts.index_products --shop-id SHOP_UUID --limit 50
python -m scripts.index_products --shop-id SHOP_UUID --limit 50 --apply
```
The first is a dry run. New catalogue rows require another index run; stale names are ignored. Product suggestions are advisory and exact IDs are revalidated. No customer embeddings.

### Scheduled briefing
Create a Cloud Run Job with the existing image, command python, args -m,scripts.run_proactive,--shop-id,SHOP_UUID, service account and required environment variables. Set task count 1 and max retries 0 for pilot. Schedule once a day in Asia/Kolkata using a scheduler identity granted run.invoker on this job and an OAuth request to the Cloud Run jobs :run API. See https://cloud.google.com/run/docs/execute/jobs-on-schedule . The daily claim uses UTC, and a failed claim is intentionally not automatically re-executed; review failure logs before an operator retry.

Optional queue: deploy a SEPARATE Cloud Run service with command uvicorn and arguments app.task_worker:app,--host,0.0.0.0,--port,8080. No unauthenticated access. Set HISAAB_PRIVATE_WORKER=1, HISAAB_WORKER_SHOP, HISAAB_WORKER_AUDIENCE=worker HTTPS origin, HISAAB_WORKER_INVOKER=exact task service account email. Grant that identity run.invoker on the worker, and permit the enqueue identity to use that service account. Create a single-purpose queue, low dispatch concurrency and max attempts. Run:
```sh
python -m scripts.enqueue_daily --project PROJECT --location REGION --queue QUEUE --worker-url https://PRIVATE-WORKER.run.app --service-account TASK_INVOKER_EMAIL
```
Add --apply only after reviewing configuration. A scheduled enqueue can invoke this command as a Cloud Run Job. Do not run both paths for the same shop. Queue retries do not retry an ambiguous paid workflow after the daily claim. No automatic supplier orders or customer messages.

### Firebase native notifications
Build Flutter with authorized Firebase options using dart-defines HISAAB_FIREBASE_PROJECT, HISAAB_FIREBASE_SENDER_ID, HISAAB_FIREBASE_API_KEY, HISAAB_FIREBASE_ANDROID_APP_ID, HISAAB_FIREBASE_IOS_APP_ID, in addition to HISAAB_API_URL. These are Firebase client identifiers, not privileged server credentials. Use official FlutterFire setup for the native platforms, disable FCM auto-init until opt-in, configure Android notification permission and iOS Push Notifications capability, APNs key and signing; see https://firebase.google.com/docs/cloud-messaging/flutter/get-started . The native shell bootstrap adds Android POST_NOTIFICATIONS. Native iOS push entitlements and actual Firebase configuration must be supplied during signed builds. No credentials committed. In Settings choose Enable briefing notifications. Expired or revoked owner registrations are ignored. Generic alerts contain no money/customer/product details. Sign-out unregisters/deletes the token best-effort; server expiry and active membership checks are secondary controls.

### Evidence and benchmark
Use actual consented QA recordings with labelled clean/noisy/code-switched conditions and a manifest as documented in scripts/evaluate_cloud.py. Test fixtures are isolated temporary SQLite data, never seeded into production. Dry run then explicit capped execution:
```sh
python -m scripts.evaluate_cloud --manifest QA/manifest.json --max-cases 100
python -m scripts.evaluate_cloud --manifest QA/manifest.json --max-cases 100 --output QA/results.json --apply
python -m scripts.evaluate_vertex --dataset QA/results.trajectory.jsonl --max-cases 100 --apply
```
The local report measures Chirp 3 + ADK end-to-end time, transcript WER, draft type/amount, required tool calls, and whether any unapproved financial changes occurred. The Vertex script evaluates TOOL-NAME trajectories only; it requires the optional google-cloud-aiplatform evaluation SDK and pandas (install in a separate evaluation environment). It does not establish argument correctness or Gemini Live latency. Actual Gemini Live time-to-first-audio, real device noise/code-switch tests, and billed cost per successful transaction still need measurement. No fake benchmark values.

## Deferred release work
Firebase App Check, Crashlytics, Performance Monitoring, Remote Config, web push, GCS document retention, and BigQuery analytics are not enabled or integrated here. Prioritize App Check and mobile crash monitoring after registering the real app IDs and signing configuration. Invoices are intentionally not persisted in this iteration. Do not treat this as production readiness; actual provider access, physical-device microphone/push behavior, all locale/RTL validation, and privacy/security review are required.
