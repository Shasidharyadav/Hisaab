# Stock Setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** First-run stock setup page with bulk entry, submit and skip.

**Architecture:** New ES module `static/setup.js` owns the row conversion and the page's behaviour; `static/app.js` routes to it on first run. No backend change: rows post to the existing `POST /api/products`.

**Tech Stack:** Vanilla JS modules, FastAPI, pytest + Playwright.

**Spec:** `docs/superpowers/specs/2026-12-05-stock-setup-design.md`

## Global Constraints

- Units map kg→`g` ×1000, litre→`ml` ×1000, piece→`unit` ×1; price ₹→paise ×100 rounded.
- Skip key: `localStorage['hisaab-setup-skipped:'+sessionKey]`.
- English-only new strings; `scripts/generate_localizations.py --check` stays clean.
- Run: `env -u GOOGLE_CLOUD_PROJECT .venv/bin/python -m pytest -q tests`. Baseline 89 passed / 6 skipped.

## Review Focus

1. Submitting twice quickly → no duplicate products (button disabled while saving); pinned by `test_submit_is_single_flight`.
2. Duplicate product name → that row stays with the server's message, others save; pinned by `test_duplicate_row_stays_with_error`.
3. Decimal stock for pieces (e.g. 2.5 soaps) → row error, nothing saved for that row; pinned by `test_setup_row_conversions`.
4. Shop that already has products → never auto-redirected to setup; pinned by `test_existing_shop_opens_home`.
5. Operator (non-owner) in production gets 403 per row → shown per row (covered by the same per-row error path as 2).

---

### Task 1: Setup page, conversions, first-run routing, skip

**Files:**
- Create: `static/setup.js`, `tests/test_setup.py`
- Modify: `static/index.html` (new `#page-setup` section; Stock page "Set up stock" button; onboarding card button → setup page), `static/app.js` (`navigate` allow-list, `enter()` routing, wire module), `static/style.css`, `static/sw.js` (add `/assets/setup.js`, bump to `hisaab-shell-v18`), `tests/test_mobile.py` (skip setup first)

**Interfaces:**
- `export function setupRow(row: {name, unit:'kg'|'litre'|'piece', price, stock, threshold}) -> {name, unit:'g'|'ml'|'unit', price:int, stock:int, threshold:int} | null` (null for a blank row; throws `Error(message)` for an invalid filled row).
- `export function initSetup({ api, onDone(count:number), onSkip() }) -> { reset() }`.

- [ ] **Step 1: Failing tests** in `tests/test_setup.py`: `test_setup_row_conversions` (kg/litre/piece cases, blank → null, decimal pieces throws, price 60.5 → 6050), `test_new_shop_lands_on_setup_and_submits` (two rows → Home, notice contains '2 products added', `/api/state` values from the spec), `test_skip_goes_home_and_is_remembered`, `test_duplicate_row_stays_with_error`, `test_submit_is_single_flight`, `test_existing_shop_opens_home`.
- [ ] **Step 2: Run** → fail (no `/assets/setup.js`, no `#page-setup`).
- [ ] **Step 3: Implement** markup, module, routing, styles, service worker.
- [ ] **Step 4: Update `tests/test_mobile.py`** to click `#setupSkip` before its first Home assertions.
- [ ] **Step 5: Run full suite** → all pass; l10n check clean.
- [ ] **Step 6: Commit** `feat: first-run stock setup page with skip`.
