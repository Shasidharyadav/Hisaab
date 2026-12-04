# Build plan — actual product, no seeded business data

## P0
- Run CI; onboard real or consented test shop records.
- Enable Google Cloud APIs and ADC, test real Live audio and ADK tool calls with actual project.
- Validate multilingual sale correction, credit-limit denial, stale confirmation and idempotent retries.
- Replace local single-shop storage with authenticated Firestore transactions before public Cloud Run deployment; add secure identity/tenant checks and confirmation binding.
- Deploy ADK to managed Agent Runtime and register with Gemini Enterprise when provisioned access is confirmed.

## P1
- Verify offline queue across network failure and browser restarts; add queue expiration, retry IDs and visible review status.
- Evaluate 100+ held-out voice commands across Telugu, Hindi, English, code switching and recorded noise conditions with speaker consent.
- Measure first response, draft and commit latency distributions, slot exact-match and task success. Never claim accuracy until measured.
- Collect billed usage, runtime, database, storage and network costs; reconcile against actual billing and divide by successful transactions including failed attempts.

## P2
Invoice images, configurable business adapters, external integrations, durable outbox, safe reversals, stock/price updates and production UI polish. Offline ASR and external actions are not MVP claims.
