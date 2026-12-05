# Engineering decisions (ADR index)

These are design rationales for the current implementation, not claims that a comparative performance benchmark has been run.

| Decision | Why selected | Trade-off / revisit trigger |
|---|---|---|
| Gemini Live for voice | Native audio conversation and function calls match hands-free workflow; avoids building a separate ASR/LLM/TTS pipeline for the initial cloud path. | Requires internet, supported model/region and actual latency/noise evaluation. Offline capture is not offline inference. |
| Google ADK for typed commands | Explicit agent instruction and registered tools make business capabilities reusable and reviewable, with a path toward managed runtime. | Coordinator delegates to nine specialists and Live uses the same runner; per-command ADK sessions plus bounded entity memory. Verify model and ADK SDK compatibility; full conversational memory and deployment verification later. |
| Deterministic preview + explicit commit | LLM output can be incomplete or incorrect; financial totals and permission checks require reproducible logic. | Extra review step adds user effort; never remove it solely to improve latency. |
| Firestore in cloud | Managed persistence, tenant-scoped documents and transactions suit a low-operations prototype; aligns with Google Cloud environment. | Hot totals document and bounded lists; complex relational reporting, contention and cost must be measured. Consider aggregation/pagination or relational alternatives if evidence warrants. |
| SQLite for development | Standard library, no DB credentials or external setup, isolated test databases. | Not durable shared cloud storage; local data does not migrate automatically. Never expose local mode publicly. |
| Firebase Authentication | Managed identity, revocable session cookies and membership provisioning avoid custom password storage. | Requires a real Firebase project; current operator/owner permissions are equal and membership is single-shop. |
| FastAPI + Pydantic | Typed HTTP/WS boundaries, readable tool integration, local OpenAPI docs and Python compatibility with ADK. | Async/sync boundary and request limits need load testing; production OpenAPI disabled. |
| Mobile PWA + native web APIs | One responsive client for Android/iPhone/desktop; installable without native app store builds; AudioWorklet and IndexedDB support the core voice workflow. | HTTPS and browser capability requirements, OS microphone policies and limited background/offline sync. Native APK/IPA not delivered. |
| Cloud Run container | Managed HTTPS container service, runtime service identity, bounded concurrency and scaling rather than maintaining VMs. | WebSocket timeout/reconnection, cold starts and cost trade-offs must be measured. Container build does not equal deployment. |
| Integer paise + quantities | Avoid floating-point ledger drift; price basis explicit for grams/ml/units. | Per-line rounding policy must remain consistent; taxes and invoice compliance are outside current scope. |
| Explicit local audio queue | Capture unreliable-network speech with consent and allow deliberate replay. | Not fully offline business transactions, no automatic replay, queue can be lost if browser storage is cleared. |
| GitHub Actions | Repeatable verification of backend, browser, emulator and build before integration. | Tests are bounded; emulator and fake auth checks do not prove actual cloud provider behavior or security certification. |

## Change process

For a change to architecture, record context, alternatives, selected decision, consequences, rollback and acceptance evidence in this file. Do not describe roadmap proposals as shipped features.

## Draft freshness follows the observed entity version

A sale or movement draft stores the versions of reviewed stock and customer records
alongside the calculated preview. Commit checks these versions inside the same
transaction as the financial writes. This rejects a draft even when later
transactions restore the original stock or balance. Firestore uses the document
update timestamp from the transactional read. SQLite uses stock and balance
triggers and additive metadata tables, preserving the existing financial tables and
receipts. Canonical UUIDs are grouped before quantity and price calculation so
equivalent input spellings refer to one product.

At rollout, pending drafts created by the previous implementation require a new
review. Committed receipts remain replayable. Drain older application revisions
before accepting approvals so requests consistently apply the new freshness
check. Rollback to code before this change restores the previous approval
behavior. SQLite revision metadata for expired drafts follows the existing draft
retention gap.
