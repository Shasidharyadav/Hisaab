# Requirements tracker — hackathon submission (due 2026-12-06 afternoon)

One line per request from Preetham, in his words where possible. Status is evidence-based:
"done" means implemented with passing tests on branch `feature/product-v2` (based on teammate's
`develop`); "verify" means it still needs a real-device/live check.

| # | Requirement | Status | Owner / evidence |
|---|---|---|---|
| 1 | "Hey Hisaab" wake word, local in the browser while the tab is open | done, verify on real mic | static/wake.js; tests/test_wake.py |
| 2 | Hey Hisaab showed "not available" on Chrome 142 (en-US downloadable) | done, verify | en-IN→en-US fallback; prefer installed pack |
| 3 | AI replies fast and actually work | done on develop design, verify live | develop single agent; models verified 2026-12-06: gemini-3.5-flash-lite + gemini-3.8-live in asia-south1 |
| 4 | English, Hinglish and Telugu understood (sale drafts + questions) | done | real Gemini 2026-12-06 on merged branch: EN/Hinglish/Telugu/Telugu-English sales correct; Telugu-script 3/3 after English-letters fix; questions 1.5–2 s |
| 5 | Stock setup page after login, Submit saves stock | done | static/setup.js; tests/test_setup.py |
| 6 | Skip button → straight to Home to add credit while serving | done | same |
| 7 | Live demo URL | deployed (old branch), redeploy pending | https://hisaab-642172058998.us-central1.run.app — logs: https://console.cloud.google.com/run/detail/us-central1/hisaab/logs?project=hisaab-516720 |
| 8 | Repo link | Preetham pushes himself (personal account); Claude must NOT push | local branch feature/product-v2 |
| 9 | Assistant creates a new customer when the named customer doesn't exist | done | real Gemini: 'for Ramesh on credit' created Ramesh + credit draft; tests/test_ledger.py |
| 10 | Credit limit must not block a sale; warn the shopkeeper instead | done | preview warnings; limit 0 = no limit; SQLite + Firestore emulator tests |
| 11 | Update a customer's credit limit/amount | done | POST /api/customers/{id}/limit + customer sheet Edit limit |
| 12 | Credit page useful: see each customer's credit sales and payments | done | GET /api/customers/{id}/ledger + static/credit.js; Firestore indexes READY 2026-12-06 |
| 13 | A way to remove (undo) a wrong sale | done | POST /api/sales/{id}/void (stock + dues + totals restored); Undo in Activity and ledger |
| 14 | Assistant replied twice in one bubble | done | push-to-talk on Vertex; one bubble per turn; tests/test_voice_turns.py |
| 15 | Same sale got prepared/recorded twice | done, verify live | Cloud Run logs 21:34:01–15 (old build): two voice workflows within 1 s, each calling prepare_sale twice. Fixes: push-to-talk (one turn per press) + develop's single draft per request |
| 16 | Stuck on "Working on it" until page refresh | done | 30 s reply watchdog + develop's cancel/timeout |
| 17 | Visible logout | done | header Sign out (static/credit.js) |
| 18 | Hisaab agent can add stock (new products) by voice/text | done | product created at 0 stock; opening stock becomes a receive-stock draft the owner approves (review finding) |
| 19 | Multi-user: Admin option on login page → admin panel to see/manage users | done, verify live | app/admin.py, static/admin.js; Firebase Auth faked in tests |
| 20 | New users log in and add their own stock (manually or via Hisaab) | done, verify live | admin creates shop owner → setup page / add_product_by_name |
| 21 | "What is the stock status" → "no access", worked later | done | stock phrases → instant full stock summary (EN/Hinglish/Telugu); rule: always use tools |
| 22 | "Asks to start a new session" | closed — Preetham clarified it never asked; he restarted after no reply (covered by #16) | — |
| 23 | Use teammate's develop changes where good | done | branch built on origin/develop 9944fd7 |
| 24 | Database choice | decided: Firestore (already implemented, free tier, credits) | — |
| 25 | Node/React frontend rewrite | deferred to after submission (agreed 2026-12-05) | — |
| 26 | Refactor for efficiency without breaking features | ongoing, per change | — |
| 27 | Typed answer shown twice (bubble + reply panel) | done | answer only in bubble; panel keeps observations |
| 28 | Staff (operator) accounts see owner-only buttons | done | hidden for operators (tests/test_roles_ui.py) |

## Team testing feedback (2026-12-06, plan: 2026-12-06-team-feedback.md)

| # | Requirement | Status | Owner / evidence |
|---|---|---|---|
| T1 | Chat shows paise as rupees (₹40 → ₹4,000; Shashi: ₹10 → ₹1,000) | done | model_view: model sees rupee text only; tests/test_ai_correctness.py; real Gemini flash-lite: ₹10/₹8/over by ₹2 |
| T2 | Assistant forgets "same customer / product" after discard or switch (Shashi) | done | memory by name; real Gemini: discard + follow-up and Telugu switch OK; remembered names used only when referred to (3/3) |
| T3 | Similar-name check before creating a customer (form + assistant) | done | app/names.py; assistant asks 'Is this Ramesh or a new customer?' (real Gemini); form 409 'Add anyway?'. Enforced in prompt only for the assistant (review minor) |
| T4 | Undo a sale by asking the assistant (owner still confirms) | done | find_last_sale → Undo dialog; real Gemini OK; AI never voids |
| T5 | Units dropdown: kg, g, L, ml, pcs, packet, box + pack size (design A for sizes) | done | static/stock.js, setup.js; AI sells by packet/box/piece; '2 toothpaste' asks which size. Known limit: flash-lite may turn 'box' into pieces (~1/3); review card shows it |
| T6 | Edit product incl. low-stock threshold | done | PATCH /api/products/{id}, edit sheet; tests/test_products*.py, test_stock_ui.py |
| T7 | Low-stock notifications (toast, Stock badge, Home card) | done | tests/test_stock_ui.py |
| T8 | Stock page usable (rows show unit, price, threshold, Edit) | done | tests/test_stock_ui.py (320px) |
| T9 | Edit / delete customer | done | PATCH/DELETE /api/customers/{id}; delete only at ₹0; tests/test_customers.py, test_credit.py, test_firestore.py |
| T10 | Admin: reset a user's password | done | POST /api/admin/users/{uid}/password, revokes sessions; tests with fakes only — verify live |
| T11 | Mobile back button closes the app | done, verify on phone | static/nav.js; tests/test_nav.py |
| T12 | Product variants as one product (design B) | roadmap | deferred, agreed 2026-12-06 |

Verification 2026-12-06 16:45: full suite with Firestore emulator 488 passed, 0 failed (branch feature/product-v2,
f4e0196). Fresh whole-branch review: no Critical; Important (box/packet treated as pieces) fixed.
Deferred minors from review: assistant similar-name check is prompt-only; SQLite product rename casefold for
accented names; typical_quantity/reorder quantities reach the model without a unit; deleted customer's payments
show as 'Record' in Activity.
