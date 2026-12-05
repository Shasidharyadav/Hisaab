# Hisaab · Team KeyStone

**Speak. Reason. Execute.**

Voice-native agentic workflow automation for small businesses | Build with Gemini · PS 02

Hisaab turns natural spoken or typed business instructions into validated, reviewable operations on real shop data. The first use case is the kirana counter: a shopkeeper can ask about stock or customer credit, prepare a multi-item sale, correct the payment split, and confirm the transaction. Stock, sales, credit and reorder-review records then update together. The AI interprets and selects tools; deterministic code decides whether a financial write is allowed.

> Status: working mobile/web prototype and production-oriented server implementation. Local and emulator CI passed. Actual Google Cloud deployment, Firebase provider login, live Gemini/ADK calls and measured voice benchmarks still need an authorized project and acceptance testing. No production certification or fabricated metrics.

## Quick start — Docker (no credentials required)

With Docker Desktop or Docker Engine + Compose installed, clone this repository, switch to `develop`, then run from its root:

```sh
docker compose up --build -d --wait
```

Open http://localhost:8080. This is an empty local SQLite demo with a persistent named volume, not an authenticated production deployment. Manual workflows work without Google Cloud. For local AI using a Gemini Developer API key, see the optional Compose override in [the developer guide](docs/DEVELOPER_GUIDE.md). Vertex AI remains the production route. The port is published only on loopback and the demo checks Host and Origin. Stop with `docker compose down` (keeps records); restart with `docker compose up -d`. Inspect logs with `docker compose logs -f app`. Never expose the unauthenticated demo to a network or import real customer records. `docker compose down -v` deletes the demo volume permanently.

## Quick start — Python (alternative, no credentials required)

Use Python 3.11 or 3.12 and Git. Run from the repository root:

```sh
git clone https://github.com/Shasidharyadav/Hisaab.git
cd Hisaab
git switch develop
python -m venv .venv
```

Activate the environment: on macOS/Linux use `source .venv/bin/activate`; on Windows PowerShell use `.\.venv\Scripts\Activate.ps1`.

```sh
python -m pip install -r requirements.txt
python -m pytest -q tests/test_core.py tests/test_security.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) for the app and [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) for local API documentation. Add your own products and customers, then make a sale. The database is created automatically; no separate database installation or seed script is required. Missing cloud configuration does not invent an AI response: use the manual transaction path until Gemini is configured.

## Architecture at a glance

```mermaid
flowchart TD
    U[Web and Flutter] --> A[FastAPI gateway]
    A --> L[Gemini Live voice]
    A --> D[ADK typed commands]
    A -->|Read-only shortcuts| T[Scoped business functions]
    L --> T
    D --> T
    T --> P[Deterministic sale preview]
    P --> R[Human review in app]
    R --> C[Authenticated commit API]
    C --> F[Atomic Firestore transaction]
    F --> E[Sale + stock + ledger + reorder draft]
    A -. local mode .-> S[SQLite]
```

Typed commands use ADK. Gemini Live calls the same scoped business functions directly for voice. The functions handle entity resolution, units, prices, stock and credit checks. The app presents a reviewable draft before an authorized user records a transaction. The six shipped typed report shortcuts run without a model. See [V3 architecture](docs/V3_ARCHITECTURE.md) and the [measured performance report](docs/V3_PERFORMANCE_REPORT.md).

## Documentation

| Read | Purpose |
|---|---|
| [V3 architecture](docs/V3_ARCHITECTURE.md) | Interactive request flow, business policy, and rollback |
| [V3 audit](docs/V3_ENGINEERING_AUDIT.md) | Findings, fixes and validation evidence |
| [Product & AI-native design](docs/AI_NATIVE.md) | Problem, capabilities, tool boundaries and why AI matters |
| [Architecture](docs/ARCHITECTURE.md) | System components, execution sequences and trust boundaries |
| [Engineering decisions](docs/DECISIONS.md) | Why Gemini, ADK, Firestore, Firebase, FastAPI, PWA and Cloud Run |
| [Developer setup](docs/DEVELOPER_GUIDE.md) | Local, cloud-enabled development, tests, troubleshooting |
| [Database](docs/DATA_MODEL.md) | SQLite/Firestore schemas, consistency, isolation, retention |
| [API & audio protocol](docs/API.md) | API routes, units, authorization, errors, WebSocket events |
| [Design system](docs/DESIGN_SYSTEM.md) | Voice-first product design and mobile interaction rules |
| [Mobile experience](docs/MOBILE.md) | Screens, onboarding, installation, offline behavior |
| [Security](docs/SECURITY.md) | Threat model, implemented controls, release gaps |
| [Deployment](docs/DEPLOYMENT.md) | Cloud provisioning, runtime configuration, release gate |
| [Evaluation](docs/EVALUATION.md) | Latency, noise, code switching, accuracy and unit economics |
| [Status & roadmap](docs/BUILD_PLAN.md) | Implemented vs verified vs pending |
| [Contribution guide](CONTRIBUTING.md) | Feature branches, CI, coding and review rules |
| [Agent instructions](AGENTS.md) | Invariants for developers and AI coding tools |

## Source map

```text
app/main.py                HTTP/WS boundary and authentication
app/security.py            Firebase session and shop membership
app/core.py                Shared deterministic preview + SQLite adapter
app/firestore_store.py     Cloud transactions and scoped records
app/live.py                Gemini Live audio and function calls
hisaab_agent/agent.py      ADK text agent and business tools
static/                    Responsive mobile PWA, audio worklet, offline queue
scripts/provision_shop.py  Operator-controlled shop membership
tests/                     Isolated policy, API security, browser, Firestore tests
evals/                     Written evaluation cases and empty results template
docs/                      Design, setup, API, storage, deployment and verification
.github/workflows/ci.yml    Three CI jobs
Dockerfile                 Non-root Cloud Run container
firestore.rules            Deny direct client access
```

## Deploying with Google Cloud

Install `requirements-cloud.txt`, configure environment variables from `.env.example`, provision the authorized project, and use Application Default Credentials (ADC) in development or a dedicated Cloud Run service identity in production. Follow the [deployment guide](docs/DEPLOYMENT.md) before exposing external ingress. The same app selects SQLite for local development or authenticated Firestore for cloud mode. Cloud Run refuses local mode.

## Verification

[PR #3 — authenticated cloud backend](https://github.com/Shasidharyadav/Hisaab/pull/3) passed the test, Firestore emulator and container jobs in [CI run 47311313840](https://github.com/Shasidharyadav/Hisaab/actions/runs/47311313840) and merged into develop. These checks do not establish real provider integration, production performance, or a deployed URL. Test records exist only in disposable test databases; the application starts empty.

Branch policy: `main` is the stable release branch; `develop` integrates reviewed feature branches. See the contribution guide. No credentials or actual customer records belong in Git.

## Team and hackathon submission

See [Team KeyStone contributors](CONTRIBUTORS.md) and the [submission pack](submission/README.md), including the prototype brief, build journey, demo script, presentation outline and evaluation evidence. Actual deployment and demo links remain pending.
