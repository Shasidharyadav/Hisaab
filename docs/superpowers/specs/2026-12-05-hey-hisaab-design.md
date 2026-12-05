# "Hey Hisaab" wake word and Vertex location split — design

Status: approved by Preetham on 2026-12-05 ("go"). Hackathon submission due 2026-12-06 afternoon.

## Intent

The shopkeeper's hands are busy at the counter. Saying "Hey Hisaab" should start the
same voice assistant that tapping the mic starts, then let them speak the request
("likho 2 kilo chawal…") without touching the screen. Requirement from Preetham:
wake-word detection is **local** (no audio leaves the device for detection) and only
needs to work **while the browser tab is open**.

During setup we also found that the project's Gemini models live in different Vertex
locations, which blocks the AI features entirely until fixed; that fix is in scope.

## Goals

1. Opt-in "Hey Hisaab" toggle on the Speak screen; while on, the app listens locally
   for the wake phrase and, on hearing it, starts the existing Gemini Live session
   exactly as the mic button does.
2. Wake-started sessions end by themselves after the speaker goes quiet, so the flow is
   hands-free end to end. Manual (tapped) sessions keep today's behaviour.
3. Gemini text models (ADK planner, invoice scan, mobile voice) and the Live voice model
   both work on project `hisaab-516720`.

## Non-goals (this round)

- React/Vite rewrite, admin page, database changes, broad refactors — after submission.
- Voice approval of sales. Committing a sale stays an explicit tap (AGENTS.md invariant).
- Background / locked-screen listening, Safari/Firefox support, cloud fallback for wake.

## Anti-goals

- Any always-on streaming of shop audio to the cloud.
- Breaking the existing manual voice flow, offline queue, or any current test.

## Approaches considered

| Approach | Trade-off | Verdict |
|---|---|---|
| Picovoice Porcupine (WASM, custom keyword) | Best accuracy, fully local; needs an AccessKey. Forum reports say free AccessKeys stopped working after 2026-06-30 (not confirmed on Picovoice's site). | Rejected: account/licence risk before deadline |
| **Chrome on-device Web Speech (`processLocally = true`)** | Free, no account, local; Chrome-only; one-time ~60 MB language pack; general recogniser, so phrase matching must tolerate spelling variants | **Chosen** |
| Train own model (openWakeWord/ONNX in browser) | Free and local but needs a training pipeline and tuning | Rejected: too slow for deadline |

## Design

### Wake word (`static/wake.js`, new ES module)

- Feature detection: `SpeechRecognition` (fall back to `webkitSpeechRecognition`) and the
  static `SpeechRecognition.available`. If missing → toggle disabled, "Needs Chrome".
- On toggle-on (a click, so it has the transient activation `install()` needs):
  `available({langs:[lang], processLocally:true})` → `available` starts; `downloadable`
  calls `install({langs:[lang], processLocally:true})` and shows progress; `unavailable`
  → disabled with reason. Language: `en-IN` if available on-device, else `en-US`.
- Recogniser: `continuous = true`, `interimResults = true`, `processLocally = true`.
  Chrome ends sessions periodically; restart on `end` while armed. Errors:
  `not-allowed` → disarm with message; `service-not-allowed` → language pack missing.
- Matching (pure function, unit-tested): lower-case, strip punctuation, accept "hey/hi/hay/a"
  + "hisaab/hisab/hisaap/his ab/he saab/hi saab" style variants.
- Gating: app passes a `canListen()` callback. The module checks it every 500 ms while
  armed and stops the recogniser when false: recording, connecting, processing, audio
  playing, a draft awaiting approval, tab hidden, or signed out. So it never hears the
  assistant's own voice and never interrupts a review.
- On match: stop the recogniser, then call the app's `onWake()`, which starts listening
  through the existing mic path in hands-free mode.
- UI: a toggle button `#wakeToggle` (aria-pressed) and status text `#wakeStatus` in the
  voice console. Visible "Listening for 'Hey Hisaab'" indicator while armed. Off by
  default on every load.

### Hands-free stop (in `static/app.js`)

- A `handsFree` flag is set only for wake-started sessions.
- Using the worklet's existing RMS `level` messages: once speech has been heard
  (level above a threshold), ~1.5 s of continuous quiet calls the existing
  `stopRecording()`. No speech within 8 s also stops. Thresholds are constants to tune
  on a real microphone.

### Service worker

- Add `/assets/wake.js` to the app-shell list and bump the cache name so installed
  copies refresh.

### Vertex location split

- `app/live.py` reads `GEMINI_LIVE_LOCATION`, falling back to `GOOGLE_CLOUD_LOCATION`,
  then `us-central1` (unchanged behaviour when unset).
- Verified on 2026-12-05 against `hisaab-516720`: `gemini-live-2.5-flash-native-audio`
  works only in `us-central1`; `gemini-3.5-flash` (and 3.7/3.8) work only at `global`;
  `gemini-2.5-flash` returns 404. `.env.example` and docs updated accordingly.

## Testing

- Unit-test the phrase matcher and the availability/disabled states in Playwright
  (stub `SpeechRecognition`), and simulate a wake event to check it triggers the mic path.
- Existing suite must stay at the 2026-12-05 baseline: 64 passed, 5 skipped.
- Real-microphone check by Preetham in Chrome (CI cannot test real speech).

## Builder's calls (marked as mine)

- New UI strings are English-only for now; `tr()` falls back to English. Adding them to
  the ten ARB files needs reviewed translations — after submission.
- Toggle state is not persisted (privacy, and install needs a click anyway).
- Words spoken in the same breath as the wake phrase are not forwarded; the user
  speaks the request once listening starts.
