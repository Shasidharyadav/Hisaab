# Requirements tracker — hackathon submission (due 2026-12-06 afternoon)

One line per request from Preetham, in his words where possible. Status is evidence-based:
"done" means implemented with passing tests on branch `feature/product-v2` (based on teammate's
`develop`); "verify" means it still needs a real-device/live check.

| # | Requirement | Status | Owner / evidence |
|---|---|---|---|
| 1 | "Hey Hisaab" wake word, local in the browser while the tab is open | done, verify on real mic | static/wake.js; tests/test_wake.py |
| 2 | Hey Hisaab showed "not available" on Chrome 142 (en-US downloadable) | done, verify | en-IN→en-US fallback; prefer installed pack |
| 3 | AI replies fast and actually work | done on develop design, verify live | develop single agent; models verified 2026-12-06: gemini-3.5-flash-lite + gemini-3.8-live in asia-south1 |
| 4 | English, Hinglish and Telugu understood (sale drafts + questions) | in progress | 2026-12-06 real calls on develop agent: EN/Hinglish/Telugu-English sales OK (3.4–4.6 s), Telugu & English stock questions OK; Telugu-script sale FAILED (బియ్యం not matched) → translation hint assigned to Agent 1 |
| 5 | Stock setup page after login, Submit saves stock | done | static/setup.js; tests/test_setup.py |
| 6 | Skip button → straight to Home to add credit while serving | done | same |
| 7 | Live demo URL | deployed (old branch), redeploy pending | https://hisaab-642172058998.us-central1.run.app |
| 8 | Repo link | pending Preetham's OK to push | branch feature/product-v2 |
| 9 | Assistant creates a new customer when the named customer doesn't exist | in progress | Agent 1 (ledger backend) |
| 10 | Credit limit must not block a sale; warn the shopkeeper instead | in progress | Agent 1 |
| 11 | Update a customer's credit limit/amount | in progress | Agent 1 (API) + Agent 2 (UI) |
| 12 | Credit page useful: see each customer's credit sales and payments | in progress | Agent 1 (ledger API) + Agent 2 (UI) |
| 13 | A way to remove (undo) a wrong sale | in progress | Agent 1 (void API) + Agent 2 (UI) |
| 14 | Assistant replied twice in one bubble | done | push-to-talk on Vertex; one bubble per turn; tests/test_voice_turns.py |
| 15 | Same sale got prepared/recorded twice | done (root cause: mid-utterance turn), verify live | push-to-talk; tests/test_live_input.py |
| 16 | Stuck on "Working on it" until page refresh | done | 30 s reply watchdog + develop's cancel/timeout |
| 17 | Visible logout | in progress | Agent 2 |
| 18 | Hisaab agent can add stock (new products) by voice/text | in progress | Agent 1 |
| 19 | Multi-user: Admin option on login page → admin panel to see/manage users | in progress | Agent 3 |
| 20 | New users log in and add their own stock (manually or via Hisaab) | in progress | Agent 3 (create shop owner) + #5 + #18 |
| 21 | "Sometimes unable to get stock details properly" | open — need an example request | — |
| 22 | "Tool reaching its limit, asks to start a new session" | open — need to confirm whether this is the Hisaab app or the Claude Code session | — |
| 23 | Use teammate's develop changes where good | done | branch built on origin/develop 9944fd7 |
| 24 | Database choice | decided: Firestore (already implemented, free tier, credits) | — |
| 25 | Node/React frontend rewrite | deferred to after submission (agreed 2026-12-05) | — |
| 26 | Refactor for efficiency without breaking features | ongoing, per change | — |
