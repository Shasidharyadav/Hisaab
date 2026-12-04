# Hisaab — KeyStone | PS 02

Voice-native agentic workflow automation platform. Runnable local vertical slice and Google Cloud integration scaffold for Build with Gemini.

## Quick start

Python 3.11+ recommended.

    python -m venv .venv
    python -m pip install -r requirements.txt
    python -m pytest -q
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

Activate the virtual environment before installing dependencies. Open http://127.0.0.1:8000 and /docs for API documentation.

## Demo (synthetic data)

Prepare a sale of 2 kg atta and 1 L milk (₹150). Ramesh owes ₹950 with a ₹1,000 credit limit. All-credit is blocked. Revise to ₹100 cash + ₹50 credit; confirm explicitly. One SQLite transaction updates bill, stock, credit and reorder-review events. Replay returns the original result. Dashboard uses structured input, not AI transcription. Reset by stopping the server and removing its local demo.sqlite3 only.

## Architecture and status

- FastAPI + SQLite: implemented deterministic policy, confirmation, atomic commit, idempotency and outbox.
- Browser dashboard: structured-input local demo.
- Gemini Live: optional WebSocket bridge, not yet cloud-tested; microphone streaming/playback client remains.
- Google ADK: proposal-only planner; connect to validated execution service next.
- Firestore, Firebase Auth, Agent Runtime, Gemini Enterprise registration, offline audio queue, noise tests and cost instrumentation: pending.

Install requirements-cloud.txt in a separate environment. Use gcloud auth application-default login with the authorized hackathon project. Configure variables in .env.example in your shell; verify model and region availability. No keys in the frontend. Live client sends mono PCM16 LE 16kHz and receives PCM16 LE 24kHz, with JSON draft/transcript events. ADK can be explored with adk web once configured.

## Safety

Local demo only, with synthetic data and no authentication. Before exposing publicly, add authenticated identities, tenant authorization, scoped expiring confirmation tokens, request limits, redacted logs, Firestore transactions, durable outbox, and offline deduplication. No real payments or outbound messages. Financial data comes from the authoritative store, not the model.

## Branching

main = stable; develop = integration; feature/* = changes via pull request to develop. No credentials or real customer data in Git.

See docs/BUILD_PLAN.md and evals/ for acceptance criteria and evidence collection.
