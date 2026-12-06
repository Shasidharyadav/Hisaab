# API reference

Base URL: local `http://127.0.0.1:8000`; production uses the configured HTTPS origin. JSON requests use Content-Type: application/json. Local `/docs` and `/openapi.json` expose generated schemas; disabled in production.

In production, login creates a Secure, HttpOnly, SameSite=Strict session cookie. The browser supplies it automatically on same-origin requests; do not copy it into logs or client storage. Mutating requests and WebSocket require the configured Origin. Shop identity is determined on the server, never supplied in a request payload.

## HTTP routes

| Method / route | Purpose | Body fields |
|---|---|---|
| GET /healthz | Process liveness (not full dependency readiness) | — |
| GET /api/config | Configuration flags, not proof of provider connectivity | — |
| GET /api/session | Authenticated identity/shop/role | — |
| POST /api/login | Firebase sign-in in production | email, password |
| POST /api/logout | Clear current browser cookie | empty object |
| GET /api/state | Catalogue, customers, recent sales/events/movements | — |
| GET /api/summary | All-time business totals and low stock | — |
| GET /api/telemetry | Recent observed model metrics | — |
| POST /api/products | Add product | name, unit, price, stock, threshold |
| POST /api/customers | Add customer (owner). A name similar to an existing customer returns 409 `{"detail": "Similar customer exists", "similar": [names]}` unless confirm_similar is true | name, credit_limit (optional; 0 = no limit), confirm_similar (optional bool) |
| PATCH /api/customers/{id} | Edit a customer (owner); only the fields sent change; returns {id,name,balance,credit_limit[,phone]}. A taken name is refused (409) | any of name, phone (digits, +, spaces, -; up to 20; "" clears), credit_limit (paise, >= 0) |
| DELETE /api/customers/{id} | Delete a customer with a ₹0 balance (owner); otherwise 409 "Collect or clear the ₹X balance before deleting". Past sales keep the recorded name | — |
| POST /api/customers/{id}/limit | Change a credit limit (owner); returns {id,name,balance,credit_limit} | credit_limit (paise, >= 0; 0 = no limit) |
| GET /api/customers/{id}/ledger | Customer ledger: {customer, entries} newest first, at most 100 | — |
| POST /api/sales/{id}/void | Undo a committed sale (owner, UI only; not an AI tool) | reason (1–200 chars), request_id (1–64 chars) |
| POST /api/drafts | Prepare sale | customer_id (nullable), items, cash_paise (nullable) |
| POST /api/drafts/{id}/commit | Confirm and record | approved=true, confirmation_token |
| POST /api/drafts/{id}/cancel | Invalidate pending draft | confirmation_token |
| POST /api/movements/restock | Record stock receipt | entity_id, amount, request_id, approved |
| POST /api/movements/repayment | Record credit repayment | entity_id, amount, request_id, approved |
| POST /api/agent/command | Invoke actual ADK text agent | text |
| WS /ws/live | Actual Gemini Live audio | binary PCM and JSON control |

All business routes require session authentication in production. Login, logout, config and health are public HTTP endpoints, but POSTs require allowed origin. IDs come from the actual catalogue/customer create response. Units: integer paise for money; g/ml/unit for quantities. Stock prices are per kg/litre/unit respectively.

## Local API example

The following PowerShell-independent Python example is for an **empty disposable local DB only**; it writes test records through real endpoints. Use unique names if rerunning. Start the local server first and run from the activated environment.

```python
import httpx, uuid
base = "http://127.0.0.1:8000/api/"
def post(route, body):
    response = httpx.post(base + route, json=body)
    response.raise_for_status()
    return response.json()
suffix = uuid.uuid4().hex[:8]
p = post("products", {"name": "QA rice " + suffix, "unit": "g",
    "price": 6000, "stock": 5000, "threshold": 1000})
c = post("customers", {"name": "QA buyer " + suffix, "credit_limit": 100000})
d = post("drafts", {"customer_id": c["id"],
    "items": [{"product_id": p["id"], "quantity": 2000}],
    "cash_paise": 10000})
assert d["preview"]["total"] == 12000
assert d["preview"]["can_confirm"]
print(d["preview"])
# Explicit approval for this test transaction only.
if input("Type CONFIRM to record the test sale: ") == "CONFIRM":
    result = post("drafts/" + d["draft_id"] + "/commit",
        {"approved": True, "confirmation_token": d["confirmation_token"]})
    print(result["transaction_id"])
```

Draft response contains draft_id, preview, confirmation_token and prepare_ms. Commit returns transaction_id, status, sale, events and execution_ms. A retry uses the same draft/token, not a new draft. Cancel invalidates the pending draft. For movements use one request UUID per intended operation; preserve it on retries.

Every sale preview has `issues` (block approval; `can_confirm` is `not issues`) and `warnings` (shown, never blocking). A credit limit is advisory: 0 means no limit, and a new balance above a positive limit adds a warning such as `Over credit limit by ₹120.00`.

Ledger entries are `{at (ISO-8601 UTC), kind: sale|repayment|void, sale_id, total, cash, credit, summary, voided}`. A sale entry uses the sale's amounts and a human summary (`Rice 2 kg, Sugar 500 g`); `voided` is true once undone. A repayment has total = credit = amount and cash 0. A void entry has the sale's total and cash, credit = the credit reversed, and summary `Undo: <reason>`.

Undo atomically restores stock for every line, reduces the customer's balance by the sale's credit, marks the stored receipt (`voided_at`, `void_reason`, `voided_by`; the sale facts are unchanged) and records a `void` movement. It returns `{sale_id, voided: true, restored: [{product_id, name, quantity, unit}], credit_reversed}`. The same request_id replays the same result; a second undo with another request_id is 409 `Sale already undone`; reusing a request_id for another sale is 409. Undo is refused (409) if the customer has already repaid part of that credit, because the balance would become negative. Undone sales leave the recorded sales totals (count, total, cash, credit) and outstanding credit.

## WebSocket protocol

Browser opens same-origin `/ws/live`. After the Gemini connection succeeds, the server sends JSON `{"type":"ready"}`. The client streams binary mono PCM16 little-endian at 16 kHz and sends `{"type":"end_audio"}` after the final PCM frame. The server returns PCM16 audio at 24 kHz and JSON events.

- input_transcription / output_transcription: text
- draft_preview: turn_index and display-only sale data, with `can_confirm: false`
- draft_preview_cleared: turn_index of a cancelled preview
- draft: turn_index and data (reviewable draft ID, preview and confirmation token)
- interrupted: stop playback
- turn_complete: metric
- error: safe error text

The sale preview can appear during the provider turn. Only `draft` authorizes the UI to present the approval action, and the gateway still requires explicit confirmation and revalidates the sale. An interruption or disconnect clears the provisional preview. An older client can keep using the `draft` event alone.

After rendering a preview or draft, a client may report `{"type":"client_timing","turn_index":1,"stage":"preview","elapsed_ms":1400}` on the same socket. `elapsed_ms` starts at the client Stop event. The gateway accepts a bounded duration once per published stage for the current or previous turn. This message only records diagnostics.

Production authenticates the cookie and origin, consumes a shop quota and limits the session to 300 seconds. Audio chunks are bounded to 65,536 bytes. Real provider API negotiation and audio device behavior must be tested with the actual project.

## Errors

400 invalid command/local login attempt; 401 missing/invalid session; 403 invalid production origin; 409 business conflict (credit, stale state, invalid token, quota); 413 oversized body; 422 typed validation; 502 ADK failure; 503 unavailable cloud configuration or temporary database contention; 500 unexpected failure with request ID when available. WebSocket policy violations close with code 1008 before accepting. If a response is interrupted, check the transaction history and use the same draft ID and confirmation token for an explicit retry. The server returns the existing receipt if the original commit succeeded and returns a conflict if the draft is stale. A 503 contention response does not trigger another server-side transaction after the SDK’s transaction attempts are exhausted.

## Agent Core V2 endpoints
- POST /api/actions/{id}/commit and /cancel: same confirmation contract for movement drafts.
- GET /api/agent/workflows, /context, /alerts, /briefing: scoped traces, remembered references, risk signals and latest briefing.
- POST /api/agent/context/clear and /api/agent/briefing (empty JSON): clear memory or generate read-only briefing.
- POST /api/agent/document: mime and base64 data, image up to 2 MiB (3 MiB HTTP body bound), structured review only.
- WS workflow event contains recorded workflow trace. Live calls governed business functions directly; typed managed mode may return observations.
- The voice response deadline is 20 seconds after the first `end_audio` marker. A stalled turn returns an `error` with `code: turn_timeout` and closes the socket; reconnect for another request. Cancel before approval release by closing the socket. Any unpublished draft is discarded when the storage worker drains; a delivered approval remains subject to the normal review and commit checks.

### Mobile review and live progress
POST /api/actions accepts kind (restock or repayment), entity_id and positive integer amount, returning a reviewable movement draft. POST /api/agent/command/stream accepts text like /api/agent/command but returns newline-delimited JSON events: progress (sanitized agent/tool/status metadata), result (normal command response), or error (safe message). WebSocket workflow_progress events carry the same metadata. Only the final result/draft event contains a confirmation token, delivered to the authenticated UI. The stream consumes the same per-shop quota and timeout. No model thoughts or raw tool arguments are emitted.

## Native API authentication
POST /api/mobile/login accepts the existing email/password contract without browser Origin or session cookie, and returns a Firebase session token and expiration. Native clients send Authorization: Bearer <token> over HTTPS and WSS. The gateway rejects bearer mode when an Origin or browser session cookie is present and verifies the same session revocation and membership boundary. Existing browser origin rules remain. POST /api/mobile/voice optionally accepts base64 M4A up to 2 MiB and returns a reviewable transcript only, never a business mutation. Native voice uses /ws/live with bearer authentication and the same PCM protocol.
