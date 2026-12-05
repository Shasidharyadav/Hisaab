# Mobile product experience

Hisaab is a responsive installable PWA, not a native APK or IPA. It uses a consistent green/cream interface with dedicated screens rather than a long engineering dashboard.

| Screen | Main tasks |
|---|---|
| Home | Business overview, empty-state onboarding, quick actions, attention items |
| Voice | Microphone, waveform, conversation, typed ADK command, bill preview, manual fallback |
| Stock | Add/search products, stock receipt, low-stock alerts |
| Credit | Add/search customers, approved limits, repayment |
| Activity | Transaction history, reorder suggestions, measured AI telemetry |

## Owner flow

1. In cloud mode sign in with a provisioned account; local mode is intentionally unauthenticated and loopback-only.
2. Add your own catalogue and customer records. Empty state is intentional.
3. Speak or type a business instruction with Gemini configured, or manually prepare a bill.
4. Review item quantities, cash, credit, policy issues and authoritative totals. Confirm explicitly or cancel.
5. Observe persistent stock and ledger changes, and reorder drafts when applicable.

## Install and connectivity

Open the authorized HTTPS deployment in Chrome on Android and choose Install app/Add to Home screen; on iPhone use Safari Share → Add to Home Screen. The manifest, PNG icons and service worker are provided; actual installability and microphone behavior still need real device verification. The loopback desktop app supports local browser testing.

The app shell is cached; API responses containing customer data are not cached. AudioWorklet captures PCM for streaming; when cloud is unavailable, the user can consent to local IndexedDB audio capture. The queue has a ten-record limit, a 60-second capture limit, expiry cleanup on app access and deliberate replay/delete controls. Production queue keys are scoped to shop/user. Audio replay can prepare a draft; it never silently commits. Offline business writes and offline speech recognition are not supported. On a fully offline cloud-mode restart, the app cannot authenticate and remains locked.

## Quality

Mobile Chromium browser flow passed CI on PR #3. Native Android/iOS installation, real phone microphone/audio, accessibility audit, bad-network replay, session expiry and reconnect need acceptance testing. Production sign-in and Firestore code exist; actual Firebase provider login and real project testing are pending.

V2 adds movement draft approval, invoice image review, proactive signals, latest briefing, agent tool timeline and explicit memory clearing. See AGENT_CORE_V2.md.

## Premium interaction redesign
See [Design system](DESIGN_SYSTEM.md). Home is voice-first; stock and customer entry, manual sale, invoice review and transaction approval use focused bottom sheets. All movement approvals in the mobile UI now use expiring drafts, and receipts render only after the actual commit. Voice and typed workflows stream safe observed progress; technical details live behind a disclosure.

## Native clients
A separate Flutter/Dart client is located in [mobile/](../mobile/README.md). Its native Android/iOS screens share the same API and approval policies. This is not a wrapper of the PWA. Native build and physical-device acceptance status is tracked separately.
