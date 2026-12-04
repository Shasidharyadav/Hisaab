# Hisaab product design system

Direction: a voice-led Indian small-business companion, not a generic analytics dashboard. The mobile app is an installable PWA; production data and AI requests use the same authenticated gateway.

## Visual language
- Paper #F7F7F1, ink #18352B, forest #143B2E, deep #102F26, accent #D5F49B, divider #DCE3D7, muted #596B61. Accent is reserved for the assistant/important action, not every card.
- System typeface (no external font dependency); editorial headings, tabular money, readable 14–16 px text, quiet labels. Compact ledger rows rather than grids of interchangeable cards.
- 20 px page gutter (15 on small phones), 18 px list/summary radius, 24 px voice surfaces; common CSS custom properties and SVG line icons. A central, distinct Speak tab; all five navigation icons are explicit, including credit.
- Controls at least 44 px, visible focus outlines, labelled dialogs, native focus trapping, reduced-motion preference, safe-area padding. Verify screen-reader and physical-device experience before release.

## Interaction rules
Home prioritizes direct microphone interaction and four quick tasks. Stock and Credit show records first; forms are invoked as native bottom-sheet dialogs (centered on desktop). A sale, receipt or repayment produces a server-validated draft. Review can be opened again if dismissed; explicit Discard invalidates it. Confirm creates the real persisted result and opens an itemized receipt with reference. Never show a success state before the API confirms a commit.

Voice shows connection, listening, elapsed time, real mic amplitude, processing, playback and stop-audio controls. Recorded tool/model progress is streamed to the app over NDJSON for typed commands or WebSocket for voice; labels describe observed actions, not invented reasoning. The timeline shows completed tool steps. No progress event contains tool arguments or approval secrets. The display of agent events is not a chain-of-thought view.

Ordinary screens use familiar shop language. Provider configuration details and raw technical diagnostics are moved to settings/technical disclosure. AI unavailable is an honest status; manual business workflows remain available. Image review requests consent and is review-only. The app never populates dummy business records.

## Verification
Browser CI checks real product/customer creation, sale review/discard/commit, receipt, repayment draft/commit, persistence and layout at 320, 390, 430 and 1024 px. Screenshot artifacts use a 390x844 viewport, not stitched full-page captures with misplaced fixed navigation. Fixtures are isolated QA records. Real microphone, provider progress, PWA installation and device accessibility need cloud/physical-device testing.

## Signature refinement
Compact asymmetrical voice instrument with editorial serif headings, functional prompt suggestions (prefill only; user sends), an above-the-fold text composer, current business signal counts, actionable stock and credit rows, filters and credit-limit meters. Sales show a clearly labelled estimated total; server remains authoritative. Receipts provide an explicit copy-reference action. All data remains actual; no invented chart, sales trend or AI progress. No changes to financial authority or storage.
