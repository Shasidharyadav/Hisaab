# Hisaab — Team KeyStone / PS 02

Voice-native agentic workflow automation. This is a working single-shop application with an **empty database** on first launch. Add your real catalogue and customer records; there are no seeded products, fabricated balances or hardcoded sales.

## Start locally

Python 3.11+.

    python -m venv .venv
    # activate the environment
    python -m pip install -r requirements.txt
    python -m pytest -q
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

Open http://127.0.0.1:8000. Add products (price per kg/litre/unit, stock in grams/ml/units), customers and credit limits. Build a multi-item bill, review the calculated amount, explicitly confirm; inventory, sales, credit and reorder-review events update together. Receive stock and record repayments with idempotent request IDs. Local records persist in hisaab.sqlite3; do not commit that file. Existing demo.sqlite3, if any, is not used.

## Actual Gemini integration (requires your authorized Cloud project)

Install requirements-cloud.txt. Export values from .env.example in your shell (or use uvicorn --env-file .env). Authenticate with Google Cloud ADC, e.g. gcloud auth application-default login, and verify project, enabled APIs, region and model entitlement. Start the same local app. Use microphone or ADK text command. Gemini Live uses server-proxied PCM16 audio; the ADK command uses real catalogue and sale-preparation tools. Neither model can commit; confirmation remains a separate UI action with expiring token. Missing credentials are surfaced, not simulated. Cloud integration must be tested with the actual project before claiming it works.

## Scope

Implemented: catalogue creation, customers, stock receipt, repayments, multi-item billing, transaction confirmation, credit limits, atomic SQLite writes, idempotent retries, stock event drafts, real summaries, microphone capture/playback, explicit local audio queue and ADK/Live integration code. Queue processes audio into a draft only; no automatic financial writes. Local database is single-shop; not production-ready or public-facing.

Pending: live cloud verification, Firestore + authenticated tenant isolation, Agent Runtime deployment/registration in Gemini Enterprise, production cancellation/reversal and robust durable offline sync, automated WhatsApp/UPI, real noise/code-switch evaluation and reconciled unit economics. No real payment or message is sent. Do not expose public network access before authentication and authorization. Audio queue is stored in the user's browser; delete queued recordings after use. No credentials should be committed.

Branches: main stable; develop integration; feature/* through PR. Evaluation fixtures are only test cases, not application data or measured results. See docs/BUILD_PLAN.md.

## Installable mobile experience

The responsive PWA has Home, Stock, Voice, Credit and Activity tabs, real empty-state onboarding, searchable records, a live audio console, and review-before-commit billing. On a phone use an HTTPS deployment, Safari Add to Home Screen (iOS) or Chrome Install app (Android). It is not an App Store APK/IPA. The service worker caches only the app shell; business data remains server-side. Audio saved with consent stays in browser IndexedDB for up to 24 hours (expired entries are purged when the app opens). No credentials are bundled. Never expose the current unauthenticated single-shop backend publicly. See docs/MOBILE.md.

## Production backend

Set HISAAB_MODE=production for Firebase session authentication and Firestore. Cloud Run refuses local mode. Deploy only after completing docs/DEPLOYMENT.md; use an authorized dedicated service account and a real Firebase project. Production data is server-side and shop-scoped. No cloud credentials are included. CI tests the local UI, security boundary (test identity provider), Firestore emulator, and container build; live cloud verification is still required.
