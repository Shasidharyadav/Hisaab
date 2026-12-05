# Evaluation and evidence

## What is verified

[CI run 47311313840](https://github.com/Shasidharyadav/Hisaab/actions/runs/47311313840) on PR #3 completed successfully: backend/HTTP security/browser tests, Firestore emulator tests and Docker build/import checks. Identity tests use a fake test provider; the cloud SDK imports do not execute real Gemini or Firebase calls. No measured multilingual accuracy, voice latency benchmark, production load result or billed cost is asserted.

## Real voice evaluation plan

Use a dedicated authorized test shop with deliberately created products/customers and consented speakers. Map the written legacy fixture labels (e.g., atta, milk, ramesh) in evals/seed_cases.jsonl to the actual UUIDs returned by the API; they are not production identifiers or seeded records. Normalize quantities into grams/ml/units and cash into paise. Reset or recreate controlled test records as needed between independent trials; never reset a real shop.

Target 100+ recorded trials across Telugu, Hindi, English and mixed-language instructions, with clean and realistic noisy shop conditions. Record device, model, network, speaker pseudonym and measured/estimated noise conditions separately. Keep held-out speakers/cases and include ambiguity, corrections, over-credit, stock shortage, invalid quantity, replay and cancel.

| Metric | Definition |
|---|---|
| Intent/slot exact match | Correct action, resolved IDs, normalized quantities and cash/credit fields divided by evaluated trials |
| Task success | Correct valid result or correct rejection/clarification, without unauthorized mutation |
| Unauthorized writes | Financial writes without valid explicit approval |
| Duplicate writes | Extra writes for repeated intended operation |
| End to first audio | Actual elapsed time from end of speech/control to first model audio |
| End to draft | Elapsed time from end of speech/control to reviewable draft |
| Confirm to commit | Server or client elapsed time after explicit approval; label boundary |
| Noise resilience | Report exact-match and task success grouped by language/noise |
| Unit economics | Attributable cost including failed/retried attempts divided by successful transactions |

Use monotonic timestamps; separate human approval time from machine latency. Report P50/P95 and sample counts for comparable populations, not mixed Live/ADK metric sets. The current Live server records end-control-to-first-audio/end-control-to-draft when available, which is not identical to device-perceived latency. ADK records command elapsed time. Record missing or incomplete metrics as unavailable, not zero.

## Cost measurement

Capture provider token usage when returned; Live usage may be absent. Record actual input/output audio/text, runtime, Firestore reads/writes/storage, networking and other relevant services. Reconcile with cloud billing export. Compute:
- Cost per attempted command = attributable cost / attempts.
- Cost per successful transaction = attributable cost including failed attempts / successful committed transactions.
- Monthly projection = observed usage pattern × measured cost, plus disclosed fixed/shared costs.

No current provider price or claimed monthly cost is embedded; use the actual project billing and current regional pricing. Budget alerts are not hard spending caps. Per-shop quotas and max instances are safeguards, not guarantees against overspend.

## Proposed targets, not achieved

At least 95% clean intent/slot accuracy on 100+ evaluation trials, routine machine processing under 10 seconds excluding user review, zero unauthorized/duplicate writes in controlled safety trials. Report actual outcomes even when targets fail. Store results in evals/results.csv with pseudonymized evidence; keep raw voice and real customer data out of Git.
