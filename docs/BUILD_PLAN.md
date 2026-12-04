# Prototype build plan

## P0 — end-to-end
- Redeem authorized credits, confirm project/model entitlement, configure billing budget alerts.
- Build microphone PCM streaming and playback with Gemini Live, correction, explicit UI confirmation and latency instrumentation.
- Connect ADK typed tool registry and validated dependency planner. Reject unknown tools, invalid parameters and unapproved writes.
- Move persistence to authenticated Firestore transactions with durable outbox, tenant isolation, replay protection and reversal workflow.
- Deploy Cloud Run and ADK Agent Runtime; register with Gemini Enterprise if event access permits.

## P1 — judge feedback
- IndexedDB offline audio queue with consent, retention limits, client request IDs, visible pending state and delete/review; never silently commit queued audio.
- Record 100+ clean/noisy audio trials across Telugu, Hindi, English and code-switching, multiple consenting speakers; separate test speakers, record device and noise conditions.
- Measure speech end to first audio, speech end to draft, confirmation to commit; separate user delay; report p50/p95, failures and exact slot accuracy.
- Measure billed audio/text tokens, runtime, storage, database and network; reconcile against billing export. Cost per successful transaction includes failed/retried attempts. Report attempted-command cost and fixed/shared assumptions.

## P2 — polish
Mobile UI, trace dashboard, summaries, reorder/reminder drafts. Invoice extraction, generalized domain adapters and offline ASR are roadmap. No live outbound messages or payments needed.

## Targets (not achieved)
- Real mixed-language sale with correction, credit-limit block, approval, atomic update and reorder event.
- >=95% clean intent/slot accuracy on 100+ trials.
- <10 seconds routine machine processing excluding owner delay; report actual latency distribution.
- Zero unauthorized or duplicate writes in concurrency, replay, stale draft and invalid input tests.
- Actual unit economics and 1–2 minute demo; verify submission portal fields and deadline.
