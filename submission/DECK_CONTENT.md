# Hisaab — presentation content
Team KeyStone | Build with Google Gemini | PS 02

This is the full editorial outline for the replacement [editable PowerPoint](Hisaab_Prototype_Submission.pptx) and [PDF](Hisaab_Prototype_Submission.pdf). The original designed files were unavailable. The deck condenses this outline into ten slides; the reproducible layout source is [build_submission.mjs](build_submission.mjs). The cover's existing team name is retained verbatim; confirm the official dashboard entry before altering the cover or submitting.

## 01 — HISAAB
Speak. Reason. Execute.
Voice-native business operating system for kirana stores and small merchants.

## 02 — Problem
Shopkeepers juggle sales, stock and customer credit while serving customers. Fragmented forms and ledgers interrupt the conversation. Hisaab turns natural instructions into reviewable business actions.

## 03 — Product
Mobile-first web and Flutter Android/iOS. Speak or type a sale, review the authoritative bill, then approve. Manual forms remain available. Use synthetic QA screenshots or verified real prototype screens, never personal records.

## 04 — Voice-to-sale workflow
Speak → Gemini Live → shared business tools → authoritative sale draft → explicit merchant approval → atomic sale, stock and credit update → receipt.
The model proposes; the ledger API alone records the transaction.

## 05 — V3 execution architecture
Voice: Gemini Live → shared business functions (no downstream ADK agent).
Typed language: one bounded ADK agent → the same business functions (default path; up to four model and eight tool invocations).
Supported typed report shortcuts: deterministic read-only reports, zero model calls.
All paths use authenticated shop-scoped records and deterministic business policy.

```mermaid
flowchart LR
    V[Voice] --> L[Gemini Live]
    T[Typed instruction] --> A[One bounded ADK agent]
    S[Supported typed shortcut] --> R[Deterministic report]
    L --> B[Shared business functions]
    A --> B
    R --> B
    B --> D[(Shop-scoped records)]
    B --> P[Reviewable draft]
    P --> H[Explicit merchant approval]
    H --> C[Authorized ledger API]
    C -->|Revalidate and commit atomically| D
```

The earlier V2 coordinator and nine specialist agents explain the build journey, not the current execution graph. Optional managed planning is a separate, unverified typed configuration.

## 06 — Inclusive language experience
Ten bundled interface languages and downloadable translation-pack support. Multilingual and code-switched Gemini voice accuracy is a validation target, not a measured result.

## 07 — Google technology
Gemini Live and Google ADK for voice and typed reasoning; Firestore for cloud business storage; Cloud Run deployment configuration; Flutter clients. Optional Google Cloud services are integrated as documented. Actual cloud deployment, managed/Enterprise invocation and reviewer access remain unverified.

## 08 — Governance and reliability
Authoritative pricing, stock and credit checks. Explicit approval with a valid draft token, stale-state revalidation and atomic financial updates. Tests show that retrying the same committed draft returns its original receipt; this does not deduplicate new drafts or repeated spoken requests. Scoped records and structured telemetry.

## 09 — Build and evidence
V3 merged in PR #21 at 64c8cec; post-merge CI, native mobile, release and security workflows passed.
Local SQLite product-by-ID P95: 5.402 ms → 0.393 ms (60 serial samples per revision; component benchmark only).
Live Gemini latency, voice accuracy, production Firestore behavior and billed costs remain unmeasured.

## 10 — Next milestone
Validate an authorized synthetic staging shop, real voice/typed workflows and physical devices. Collect measured latency and accuracy, record a verified 90-second demo, confirm dashboard identity and publish reviewer-accessible links. Hisaab — Speak. Reason. Execute.
