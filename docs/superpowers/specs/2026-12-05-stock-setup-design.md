# Stock setup on first run — design

Status: approved by Preetham on 2026-12-05 ("start with task 2", skip button confirmed).

## Intent

A new shopkeeper lands on an empty Home today and can only add products one at a time
from a small card. They should instead be taken straight to a stock setup page where they
enter their whole starting catalogue in one table and submit it, then see it on Home and
Stock. A shopkeeper who wants to start serving immediately (e.g. only recording credit)
can skip setup and go straight to Home.

## Goals

1. After entering the workspace (after login in production; on open in local mode), a shop
   with **no products** that has **not skipped** setup is shown the setup page.
2. Setup page: a table of rows — Product name, Unit (kg / litre / piece), Price ₹ (per kg /
   litre / piece), Current stock (in kg / litres / pieces), Low-stock alert (same unit).
   Starts with 3 rows; "+ Add row"; per-row remove. Submit saves every filled row.
3. On full success: go to Home with a notice "N products added"; Stock shows them.
   On partial failure (e.g. duplicate name): saved rows disappear, failed rows stay with
   their error; nothing is double-saved on retry.
4. "Skip for now" goes to Home; remembered for that shop on that device, so reloads land
   on Home. The setup page stays reachable from the Home setup card and the Stock page.

## Non-goals

- Server-side bulk endpoint, CSV import, editing existing products, translations of new
  strings (English-only, `tr()` falls back), changing the existing one-product form.

## Approaches

| Approach | Trade-off | Verdict |
|---|---|---|
| **Client posts each row to existing `POST /api/products`** | No backend change; reuses validation, owner-only rule and both stores (SQLite + Firestore); partial success possible but shown per row | **Chosen** |
| New bulk endpoint, one transaction | All-or-nothing, but new code in both SQLite and Firestore stores the day before submission | Rejected for now |
| Multi-step wizard | Nicer, slower to build and to use | Rejected |

## Design

- New hidden page `#page-setup` (`data-page="setup"`), not in the bottom nav. `navigate()`
  accepts `setup`.
- Conversions (pure function `setupRow(row) -> {name, unit, price, stock, threshold}` in
  `static/setup.js`): kg → unit `g`, ×1000; litre → `ml`, ×1000; piece → `unit`, ×1.
  Price ₹ → paise ×100 (rounded). Stock/alert accept up to 3 decimals for kg/litre, whole
  numbers for pieces. Blank rows are ignored; a row with a name but missing/invalid
  numbers is an error on that row.
- First-run routing in `enter()` after `refresh()`: `state.products.length === 0` and no
  `localStorage['hisaab-setup-skipped:'+sessionKey]` → `navigate('setup')`.
- Entry points: Home `#onboarding` card button and a Stock page "Set up stock" button open
  the setup page.
- IDs: `#setupRows`, `#setupAddRow`, `#setupSubmit`, `#setupSkip`, row inputs by `name`
  (`name`, `unit`, `price`, `stock`, `threshold`), `.setup-row-error`.

## Testing

- Playwright: fresh shop lands on setup; two rows (Rice 1 kg-priced ₹60, 50 kg, alert 5;
  Soap piece ₹40, 50, alert 5) submit → Home, notice, and `/api/state` has Rice
  `g/6000/50000/5000` and Soap `unit/4000/50/5`; Skip → Home and reload stays on Home;
  duplicate name keeps that row with an error while the other row saves.
- `tests/test_mobile.py` starts on Home today: it must skip setup first.
- Full suite stays green.
