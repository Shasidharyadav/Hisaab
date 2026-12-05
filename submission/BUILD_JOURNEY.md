# Build journey

We started with a voice-driven ledger for kirana stores, then connected sales, inventory, customer credit and replenishment to a shared business policy. Our earlier V2 design used an ADK coordinator and nine specialist agents. We retained its tool contracts and approval boundary but removed specialist handoffs from the default interactive path in V3.

V3 uses Gemini Live to call the shared business functions directly. Typed requests use one bounded ADK agent by default, while six supported read-only report phrases bypass the model. High-level name-based sale preparation resolves catalogue records and normalizes quantities; scoped reads and transactional batch reads reduce unnecessary database work. An authorized merchant still reviews authoritative totals and explicitly approves the draft before the ledger API records the sale, reduces stock and updates credit together. Local and Firestore emulator tests cover approval, retries of the same draft, stale-state rejection and tenant/actor isolation.

We built Flutter Android/iOS clients and a mobile-first web interface, addressed a narrow-screen layout regression and bundled ten interface languages. The V3 merge passed backend, Firestore emulator, container, security, release and native-mobile workflows. In the documented local SQLite component benchmark, product-by-ID P95 fell from 5.402 ms to 0.393 ms; this is not voice or cloud latency.

Our next milestone is to validate actual Gemini voice and typed requests, multilingual and code-switched accuracy, real-device workflows, cloud deployment and billed cost in an authorized synthetic-data staging shop. Optional managed/Enterprise integration remains unverified.
