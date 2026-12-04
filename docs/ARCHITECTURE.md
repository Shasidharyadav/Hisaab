# System architecture

## Runtime components

```mermaid
flowchart TB
    subgraph Client
      UI[Five-screen PWA]
      W[AudioWorklet]
      Q[IndexedDB offline audio]
      SW[Service worker: public shell]
      W --> Q
      W --> UI
    end
    UI -->|HTTPS / WSS| API[FastAPI]
    API --> AUTH[Firebase session verification]
    AUTH --> M[Server membership lookup]
    API --> LIVE[Vertex AI Gemini Live]
    API --> ADK[Google ADK runner]
    LIVE --> ADK
    ADK --> SPECIALISTS[Nine AgentTool specialists]
    SPECIALISTS --> TOOLS[23 scoped tool handlers]
    ADK --> TOOLS
    TOOLS --> POLICY[Shared deterministic preview]
    UI -->|Explicit confirmation| API
    API --> POLICY
    POLICY --> DB[Storage interface]
    DB -->|local| SQL[SQLite]
    DB -->|production| FS[Firestore]
    FS --> AUDIT[Sales, movements, drafts, outbox, totals]
```

| Component | Implementation | Responsibility |
|---|---|---|
| PWA | static/index.html, style.css, app.js | Navigation, forms, transcript, confirmation, dashboard |
| Audio | static/audio-worklet.js, app/live.py | PCM capture/resampling, streaming and playback |
| Offline | IndexedDB, static/sw.js | Consent-based audio queue; public shell caching only |
| Gateway | app/main.py | Typed requests, session dependencies, origin checks, WebSocket limits |
| Identity | app/security.py | Firebase login/session validation, membership, per-shop store selection |
| Model interfaces | app/live.py, hisaab_agent/agent.py | Native audio or ADK text instruction, bounded tools |
| Business policy | app/core.py | Shared sale preview; integer money and quantity validation |
| Persistence | app/core.py, app/firestore_store.py | Local SQLite or shop-scoped cloud transactions |
| Deploy | Dockerfile | Non-root Python container, Cloud Run production configuration |
| Quality | tests, CI | Local policies, mocked identity boundary, emulator transactions, browser and container |

## Sale sequence

```mermaid
sequenceDiagram
    participant U as Owner
    participant A as Mobile/API
    participant G as Live or ADK
    participant P as Policy/store
    participant F as Firestore
    U->>A: Speak or type a sale
    A->>G: Authenticated scoped session
    G->>P: get_business_state
    P->>F: Read shop data
    F-->>P: Actual products/customers
    G->>P: prepare_sale with IDs and quantities
    P->>F: Validate and create pending draft
    P-->>A: Calculated preview + confirmation token
    A-->>U: Review cash, credit, items and issues
    U->>A: Explicit confirm
    A->>P: Commit draft ID and token
    P->>F: Read current state inside transaction
    alt Valid, fresh, actor-bound draft
      F-->>P: Atomic sale, stock, ledger, totals, events
      P-->>A: Recorded transaction
    else Stale, cancelled, expired or invalid
      P-->>A: Conflict; no financial changes
    end
```

A successful retry of the same committed draft returns the existing result. Different stale drafts are rejected when business state changes. Cancellation is enforced server-side. Creating a draft itself is a write, but it does not change the financial records. Local SQLite follows the same preview semantics using BEGIN IMMEDIATE.

## Runtime modes

| Mode | Identity | Data | AI |
|---|---|---|---|
| Local | No auth, bind loopback only | SQLite file, auto-created | Disabled unless authorized project configured |
| Cloud-enabled local | No auth; use only loopback | SQLite, not cloud business DB | Real Gemini with ADC |
| Production | Verified Firebase cookie + membership | Firestore via server IAM | Vertex AI Live/ADK with service identity |

Production does not silently fall back to local mode; Cloud Run startup rejects it. Missing provider configuration fails startup in production. Firestore emulator is restricted to test use. Native store is authoritative; neither UI nor LLM is an authority for financial data.

## Reliability and observability

SQLite is single-file local development storage; Firestore uses multi-document transactions and up to five transaction attempts. Draft approval expires after 10 minutes, and cloud actor binding and token hashes protect commits. Movement request UUIDs support retry without double recording. Transactional counters feed the business overview. Outbox entries are reorder-review records; no background publisher or external supplier dispatch is implemented.

Cloud API has request-size bounds, no-store responses and request IDs. Gemini Live records server end-to-first-audio and end-to-draft metrics when available, audio duration and provider usage if supplied. ADK records command elapsed time. The Activity screen displays recent observed events; mixed latency values are not a formal benchmark. Separate workload distributions in evaluation reports.

## Known constraints

Current design is deliberately bounded: one shop per identity, 1,000 products and customers each in cloud mode, recent 100 records per history type, a single per-shop totals document, in-memory per-command ADK sessions with persisted entity context and five-minute Live sessions. Production scale, pagination, resilient reconnect, richer conversational memory and actual managed Agent Runtime deployment need more work. See the release gate and decisions.

See [Agent Core V2](AGENT_CORE_V2.md) for the unified coordinator, workflow persistence, action drafts, document review and optional managed planner.
