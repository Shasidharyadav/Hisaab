# Team feedback fixes — implementation plan

> **For agentic workers:** three parallel workstreams in separate git worktrees, each TDD.
> Steps use checkbox syntax.

**Goal:** fix the team-reported bugs and add catalogue/customer/admin editing (spec below).
**Architecture:** FastAPI + vanilla-JS PWA; SQLite `app/core.py:Store` locally and
`app/firestore_store.py:FirestoreStore` in production must stay behaviour-identical.
**Spec:** `docs/superpowers/specs/2026-12-06-team-feedback-design.md`

## Global constraints
- Base commit: branch `feature/product-v2`, includes `app/units.py`, `app/names.py`,
  `tests/test_units_names.py` (shared helpers — use them, do not fork them).
- Money is integer paise in storage and APIs; quantities integer g/ml/unit.
- Every API change lands in **both** stores and has a test (`tests/test_core.py` style for SQLite;
  Firestore tests in `tests/test_firestore.py`/`tests/test_ledger.py` style run only with the emulator).
- Owner-only writes use `Depends(owner_store)`; admin routes use `_admin` + `_same_origin`.
- `static/app.js` is minified: edit only by exact unique anchor replacement; put new UI logic in a new
  ES module (like `static/credit.js`) and import it.
- Tests: `.venv/bin/python -m pytest -q` (Playwright browser tests included). Must be green before
  each commit. Never `git push`.

## Shared interfaces
- `app/units.py`: `DISPLAY_UNITS`, `base_unit(display)`, `default_display(base)`, `display_of(product)`,
  `quantity_label(quantity, base, display=None)`, `price_suffix(display)`, `clean_pack_size(text)`.
- `app/names.py`: `similar_names(name, rows, limit=3) -> list[row]` (exact match excluded).
- Product record gains `display_unit: str` and `pack_size: str` (absent on old rows → defaults).
- `Store.add_product(n, unit, price, stock, threshold, display_unit=None, pack_size='')` (both stores;
  `display_unit` must belong to `unit`'s family). Owned by workstream B.
- `Store.update_product(product_id, changes: dict) -> product` with keys among
  `name, price, threshold, display_unit, pack_size`. Owned by B. Route `PATCH /api/products/{id}`.
- `Store.update_customer(customer_id, changes) -> customer` with `name, phone, credit_limit`;
  `Store.delete_customer(customer_id) -> {'deleted': id}` refuses unless balance == 0. Owned by C.
  Routes `PATCH /api/customers/{id}`, `DELETE /api/customers/{id}`. `POST /api/customers` accepts
  `confirm_similar: bool=False` and returns 409 `{"detail": ..., "similar": [names]}` when similar
  names exist and not confirmed. Renames must keep the name-uniqueness index consistent (Firestore
  `names` collection) in the same transaction.
- Chat API response may carry `undo_candidate: {sale_id, customer, summary, total}`; the web client
  opens credit.js's existing undo dialog for it. Owned by A.

## Workstream A — AI correctness (owns hisaab_agent/*, app/live.py, chat response wiring)
- [ ] A1 Money: one model-facing serializer converting paise fields to rupee strings for every tool
  result (search/get customer & product, drafts/previews, reports, history, alerts). Regression test:
  Shashi's repro (₹10 product, ₹8 limit, 1 piece credit) → model-visible text has ₹10/₹8/₹2, never
  ₹1,000/₹800; and equals the review card amounts.
- [ ] A2 Memory: remembered references carry names; revalidate on load; discard keeps references.
  Tests: follow-up "same customer, same product, 2 pieces" after discard prepares a draft (fake model
  or registry-level), and after explicit customer switch.
- [ ] A3 Similar names in `add_customer_by_name` (needs `confirmed_new` arg) + POLICY text.
- [ ] A4 Undo by request: read-only tool finds the sale; response carries `undo_candidate`; UI opens the
  existing dialog (owner confirms).
- Do NOT touch `add_product_by_name` (owned by B).

## Workstream B — Stock (owns product functions in both stores, product routes, stock page, setup units,
`add_product_by_name`)
- [ ] B1 `add_product` display_unit/pack_size; `update_product` + route; tests both stores.
- [ ] B2 Units everywhere: product form + setup page dropdowns (kg, g, L, ml, pcs, packet, box + pack
  size); quantity/price labels in UI and in `core.quantity_label` callers use display unit.
- [ ] B3 Stock page: each row shows name · pack size, stock with unit, price per unit, threshold, Low
  badge, Edit button → edit sheet (B1 route).
- [ ] B4 Low-stock alerts: toast after a recorded sale for products at/below threshold, Stock tab badge,
  Home low-stock card.
- [ ] B5 `add_product_by_name` accepts the new units + pack_size; docstring tells model to ask
  "packet, box or kg?" when unclear.

## Workstream C — Customers, admin, navigation (owns customer functions/routes, credit.js customer
sheet, admin.py/admin.js, navigation)
- [ ] C1 `update_customer`, `delete_customer`, routes, similar-name 409 on create; tests both stores.
- [ ] C2 Credit page customer sheet: Edit (name, phone, limit) and Delete (only ₹0 balance, confirm
  dialog); add-customer form handles the 409 "Add anyway?".
- [ ] C3 Admin reset password: `POST /api/admin/users/{uid}/password` (8–128 chars), `update_user` +
  `revoke_refresh_tokens`, audit log; admin panel button + dialog. Tests with the existing fakes.
- [ ] C4 Back button: pushState per tab, popstate closes open dialog first, Home double-back to exit.
  Playwright test.

## Review focus
1. Firestore rename/delete must update the `names` uniqueness doc atomically.
2. Model never sees raw paise in any tool, including voice (app/live.py) paths.
3. Old products (no display_unit) render exactly as before.
4. Deleting a customer must not break ledger/history views of past sales.
5. Back-button handling must not fight the existing hashchange/navigate code or open dialogs.
