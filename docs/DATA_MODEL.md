# Database and consistency

## No database installation for local mode

`app/core.py` creates `hisaab.sqlite3` on startup, or uses the path set by HISAAB_DB. The schema is created with CREATE TABLE IF NOT EXISTS; no startup seed rows. Stop the server before backing up or deleting a disposable development DB. Never delete a real shop DB to troubleshoot. A SQLite file is not automatically migrated into Firestore. The cloud database must be provisioned separately in the authorized project.

## Local schema

| Table | Primary key / main fields | Purpose |
|---|---|---|
| product | id; unique name; unit, price, stock, threshold, basis | Catalogue |
| customer | id; unique name; balance, credit_limit, phone ('' when not set; added to old DBs on start) | Ledger |
| draft | id; request, preview, result, token, expires | Review and replay |
| sale | id; payload, created | Committed sale |
| outbox | id; payload | Reorder-review event |
| movement | id; kind, request, payload, created | Restock or repayment |
| telemetry | id; payload, created | Recent model timings |

SQLite stores JSON payloads as text. It is local-only and has no tenant/identity boundary or encrypted token store. Tests use fresh temporary files.

## Cloud Firestore schema

Top-level `memberships/{sha256(firebase_uid)}` holds `shop_id`, `role`, `active`. The server derives the shop from authenticated identity. `shops/{shop_uuid}` holds provisioning metadata; all business collections are children of that shop:

| Subcollection / doc | Important fields | Semantics |
|---|---|---|
| products/{uuid} | id, name, unit, price, stock, threshold, basis | Authoritative product |
| customers/{uuid} | id, name, balance, credit_limit, phone (absent on older records) | Authoritative credit balance |
| names/{hash} | id | Casefolded uniqueness key per record type; a customer rename moves it and a delete removes it in the same transaction |
| drafts/{uuid} | request, preview, actor, token_hash, status, expires, delete_at | Pending/committed/cancelled proposal |
| sales/{draft_uuid} | payload, actor, token_hash, created | Sale record and idempotency anchor. The sale facts are immutable; an undo adds payload.voided_at, payload.void_reason, payload.voided_by |
| movements/{request_uuid} | request, payload, actor, created | Immutable restock/repayment record |
| movements/{sha256('void:'+request_id)} | request, payload (kind void, sale_id, entity_id = customer, credit_reversed, restored, reason), actor, created | Immutable sale-undo record |
| outbox/{event_hash} | payload, created | Reorder draft awaiting review |
| meta/totals | sale_count, total_sales, cash_sales, credit_sales, repayments, outstanding, product_count, customer_count | Transactional aggregate counters; an undo subtracts the sale and its reversed credit in the same transaction |
| telemetry/{auto_id} | payload, created, delete_at | AI timing/usage records |
| quota/{UTC_day-kind} | count, delete_at | Per-shop daily AI quota |

Customer ledgers query `sales` by `payload.sale.customer_id` and `movements` by `payload.entity_id`, each ordered by `created` descending with a limit. These need the composite indexes in `firestore.indexes.json` (deploy them before the ledger route is used). Locally, SQLite uses matching expression indexes, and the history-total triggers (`hisaab_totals_v2_*`) skip receipts with `voided_at`; older v1 triggers are replaced through a verified rebuild at startup.

Client Firestore rules deny direct reads and writes. The server SDK uses IAM and must enforce tenancy itself; rules do not protect against an overprivileged server identity. Use separate runtime and provisioning identities.

## Data invariants

- Money uses integer paise: ₹60 = 6000. Quantity uses integer grams, ml or units. Price basis is 1000 for weight/volume and 1 for unit. Line total is rounded as `(price * quantity + basis // 2) // basis`.
- Duplicate line items are aggregated before checking stock. Stock cannot become negative through a valid sale. The server reads price and availability from the catalogue.
- Cash defaults to full amount when omitted/null. Credit is total minus cash; credit requires a known customer. The credit limit is advisory (0 = no limit): exceeding it adds a preview warning but does not block approval. Repayment cannot exceed balance.
- New products and customers are created through API. Cloud counts and names are transactionally checked. Maximum 100 line items; up to 1,000 catalogue/customer records each per cloud shop.
- Drafts do not change stock, credit or sale totals. A valid confirm compares the fresh preview to the approved preview; stale values require a new draft.
- Cloud commit writes inventory, customer balance, sale, totals, reorder events and draft status in one transaction. Sales IDs equal draft IDs; retries return prior committed results. Movement IDs are stable UUIDs for restock and repayment.
- Reorder suggestions are review-only; an external procurement worker does not exist.

## Retention and operations

Cloud drafts expire for approval in 10 minutes; delete_at is set for one day, telemetry for 30 days, quota for three days. Actual automatic deletion requires Firestore TTL policies, not just timestamp fields. Sale and movement history has no automatic deletion configured. Design a lawful retention policy and backup/recovery process before real deployment. App list endpoints return at most 100 recent records per history category. Summary counters are all-time, not inferred from the recent list.

Offline recordings are browser IndexedDB data, not Firestore records. They are consent-based and purged on app access after 24 hours, not guaranteed deletion at that exact time while closed.

## Verification

`tests/test_core.py` tests local behavior; `tests/test_firestore.py` checks atomicity, replay, actor/tenant isolation, concurrent drafts, uniqueness and quota against the emulator. Real cloud IAM, backup, TTL, contention and billing remain acceptance gates.

## Agent Core V2 storage
Additional local tables action_draft, agent_context, workflow, briefing are created automatically. Firestore adds action_drafts (actor/hash/expiry/state), agent_context (actor hash and seven-day expiry), workflows (bounded tool/model trace, 30-day TTL field), briefings/latest, and UTC daily proactive quota claims. Enable TTL for action_drafts, agent_context and workflows as well. Committed movement records from action drafts retain the actor and token hash for replay. No raw transcripts or document images are stored by the app.
