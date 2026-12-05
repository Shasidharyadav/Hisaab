# Cloud Run deployment and release gate

## Configure your authorized Google Cloud project
1. Enable Cloud Run, Cloud Build, Artifact Registry, Vertex AI, Firestore and Firebase Authentication / Identity Toolkit APIs. Create a Firestore Native database in an appropriate region. Enable Firebase email/password sign-in. Create the actual user account in Firebase, then use `python scripts/provision_shop.py --email OWNER_EMAIL` with operator ADC after setting GOOGLE_CLOUD_PROJECT. Never publish passwords or service-account keys.
2. Use a dedicated runtime service account with Firestore data access, Vertex AI access and narrowly scoped Firebase Auth session management/read permissions. Configure the Firebase Web API key with appropriate restrictions; supply through Secret Manager if desired. Avoid broad owner/editor privileges. Apply firestore.rules using the Firebase CLI; clients do not access Firestore directly. Use an admin operator identity for provisioning, not the runtime identity.
3. Configure Firestore TTL on `delete_at` for collection groups drafts, telemetry, quota, action_drafts, agent_context, workflows, notification_devices, auth_login_limits and revoked_sessions. Enable backup/PITR as appropriate; retain immutable sales and movements according to business retention requirements. Use budget alerts, Cloud Run max instances, provider quotas and edge login rate limiting (load balancer/Cloud Armor) before opening external access.
4. Build with Dockerfile and deploy the image to Cloud Run using a dedicated identity, HTTPS, port 8080, bounded concurrency, timeout >= 300 seconds and max instances appropriate to your credits. Set HISAAB_MODE=production, GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION, GOOGLE_GENAI_USE_VERTEXAI=true, GEMINI_LIVE_MODEL, GEMINI_PLANNER_MODEL, FIREBASE_WEB_API_KEY and HISAAB_ORIGIN (exact deployed HTTPS origin, no trailing slash). Discover the assigned service URL before setting its origin. Use Cloud Run service identity/ADC, not GOOGLE_APPLICATION_CREDENTIALS with key files. Do not expose SQLite local mode. Public ingress must remain controlled until sign-in, access rules and rate limiting are verified.
5. Verify `/healthz`, valid/invalid login, revocation, isolation with two provisioned shops, actual Gemini Live audio and ADK, quota exhaustion, mobile mic permissions, offline queue and reconnect. Firebase session cookies are Secure/HttpOnly/SameSite=Strict. Authenticated mutation routes and WebSocket require the configured origin. Sign-out invalidates the presented session server-side; revoke all user tokens from Firebase admin if compromised. A live session is limited to 300 seconds and authorization is rechecked every 30 seconds.

## Architecture
Firestore document collections per shop: products, customers, sales, drafts, outbox, movements, meta/totals, telemetry, quota. Membership is derived from verified Firebase identity via server-controlled documents. Transactions use stock and customer revalidation, owner-session confirmation token hashes, actor binding, immutable sale IDs and replay checks. Product and customer counts are deliberately limited to 1000 each per shop for this prototype. Totals use one transactional counter document per shop (contention at high scale; load test before scaling). The API currently supports one shop per identity. Owners manage catalogue, customer creation, restock and repayment; operators may read and commit actor-bound sales. Further role refinement and UI/real-device acceptance remain release tasks. No real payment gateway or outbound order is enabled.

## Must pass before production release
- CI all jobs pass; live Firebase/Firestore and Gemini cloud smoke test; verify region/model access; benchmark representative loads and multiple real phones.
- End-to-end provider auth (including disabled/revoked accounts), membership access review, login throttling, monitoring and security review. Confirm retention/privacy notices for voice and customer records.
- Verify backup and recovery, alerting, incident response, dependency vulnerability scans, pinned reproducible dependency lock, migration/reconciliation procedures and durability of offline/retry flows. Current offline audio queue is local to the device, requires authentication after an offline restart in cloud mode, and does not commit financial transactions offline.
- Measure voice latency/noise/code-switch accuracy and actual billed unit economics; no invented benchmarks.
- Managed ADK Agent Runtime deployment and Gemini Enterprise registration remain separate from Cloud Run API deployment.

No actual cloud resources are created by this repository or CI. Do not mark this as production-certified until the live acceptance gates pass.

## Agent Core V2 deployment
Default Cloud Run uses the nine-specialist coordinator. For optional managed planning build with INSTALL_MANAGED_RUNTIME=1, deploy using scripts/deploy_agent_runtime.py, configure the full resource name, and verify IAM/streaming responses. For scheduled briefings configure a separate Cloud Run Job with the explicitly provisioned shop ID and Scheduler trigger. Configure additional Firestore TTL fields as described in DATA_MODEL.md. See AGENT_CORE_V2.md. No scheduler/runtime resources are provisioned by CI.

## Optional Google Cloud Translation
Follow [LOCALIZATION.md](LOCALIZATION.md) to discover, budget, generate and publish shared UI language packs with a dedicated publisher identity. Set HISAAB_TRANSLATION_PACKS=1 after publishing. No Translate API secrets are needed on devices; the read-only runtime endpoints never generate paid translations.
## Optional Google Cloud capabilities
See [GOOGLE_CLOUD_CAPABILITIES.md](GOOGLE_CLOUD_CAPABILITIES.md) for per-service opt-in, provider prerequisites, cost controls, operator scripts, FCM native build configuration and isolated evaluation. All new providers are disabled by default.

### AI model readiness

Update retired model values in the staging configuration before testing.
Google retired `gemini-2.5-flash` on October 20, 2026 and lists December 13,
2026 for `gemini-live-2.5-flash-native-audio`. The sample uses
`gemini-3.5-flash-lite` and `gemini-3.8-live` and their shared
`asia-south1` model endpoint. Verify your project entitlement and each
model's processing locations. The Cloud Run service region and the optional
managed planner resource location remain deployment choices. Record the
selected model IDs, region and response timings during staging. For rollback,
keep the working supported model values when reverting application code.
[Google lifecycle table](https://cloud.google.com/vertex-ai/generative-ai/docs/learn/model-versions) ·
[Live API migration guide](https://cloud.google.com/gemini-enterprise-agent-platform/models/live-api/migrate-from-gemini-2-5-to-gemini-3-8-live)

## Pre-deployment Vertex model smoke

Run from the repository root in a Python 3.12 environment with `requirements-cloud.txt`, `espeak-ng` and `ffmpeg` installed. Use only an explicitly authorized staging project with Vertex API enabled, model entitlement, budget/quota controls and ADC (e.g. `gcloud auth application-default login` locally). Set `HISAAB_MODE=local`, `HISAAB_SMOKE_PROVIDER=vertex`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, `GEMINI_PLANNER_MODEL` and `GEMINI_LIVE_MODEL` to the verified project/region/model values. Unset API-key variables, `K_SERVICE` and `HISAAB_RUNTIME_RESOURCE`. Then explicitly run:

```sh
python -m scripts.gemini_smoke
```

The opt-in check uses temporary SQLite shops only, attempts a text request, ADK draft, spoken stock lookup and spoken sale draft once each, stops at the first failing stage, and verifies no preapproval business mutation. SDK internals may retry within the bounded stage. No production DB, Firebase or managed runtime is used. No automatic cloud provisioning or deployment. This is a paid-provider smoke, not a representative benchmark or proof of deployed authentication/Firestore/device behavior. Run the full cloud release gate afterward. No Vertex run has yet been verified.
