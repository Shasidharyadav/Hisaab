# Security and trust boundaries

## Model is not an authorization mechanism

Every tool uses the shop-scoped store resolved by the server. A prompt, transcript, product name or model response is untrusted input. The model can prepare a draft but never receives the token as a model tool result or a commit capability. Only the user-facing application receives the confirmation token. Do not add write tools that bypass policy, identity or approval.

| Risk | Implemented safeguard | Remaining verification/work |
|---|---|---|
| Unauthorized tenant data | Firebase verified session; server-controlled membership; per-shop document paths; direct Firestore client access denied | Actual IAM/Firebase and cross-shop live test |
| CSRF / socket origin | Exact configured origin on mutating HTTP and WS; SameSite=Strict cookie | Real deployed origin, proxy and browser tests |
| Cookie theft | Secure, HttpOnly, host-only session cookie; verification with revocation check | Full session/revocation testing; logout clears cookie only |
| Unauthorized financial write | Explicit approval, actor-bound hashed token in cloud, ten-minute validity, policy revalidation | Fine-grained owner/operator authorization and secure UX |
| Duplicate / stale writes | Immutable transaction IDs, idempotency and transactional comparison | Load/concurrency and ambiguous network retry tests |
| Input abuse | Typed fields, 64 KiB body and audio chunk limits, validation redaction | Edge login rate limiting, broader abuse controls, audit |
| AI cost runaway | Shop daily text/live quotas, command/session time bounds | Cloud budgets, project quota, max instances, billing alarms |
| Sensitive audio | Explicit local save, queue partitioning, expiry cleanup, deliberate delete | Device retention/privacy verification and clear consent notices |
| Secret exposure | Env/ADC, no bundled secrets, non-root container | Dependency scanning, secret scanning, reproducible lock, IAM review |

Production uses a dedicated service identity. Firebase Auth membership records must be provisioned by trusted operators. Firestore rules deny client access; server IAM is not constrained by these rules. Cloud Run refuses local mode; production does not accept emulator env vars. Local mode is for loopback development only.

## Residual risks

One shop per identity. Owner and operator roles currently have equal capabilities. Live session authorization is checked on connect, not continuously; logout removes the browser cookie rather than revoking all issued sessions. Restock and repayment currently rely on an authenticated API confirmation boolean and idempotency ID rather than a separate expiring draft. PWA queue deletion is best effort within browser storage. A malicious or incorrect model can propose the wrong valid draft, so actual user review remains necessary. The API may log exception details in unexpected failures; audit logging and PII redaction before public launch. Do not expose real shop data until operational controls, penetration review, backup/restore and data policies are complete.

Agent Core V2 uses actor-bound movement drafts for AI-initiated receipts and repayments; existing manual movement endpoints still use authenticated confirmation boolean. Managed planner is isolated from database access and returns an untrusted bounded plan. Read-only briefings cannot prepare drafts. Per-run budgets and five-minute voice session bounds limit model/tool calls, not absolute spend. Image uploads are bounded and MIME signature-checked; document content remains untrusted and reviewed. See AGENT_CORE_V2.md.
