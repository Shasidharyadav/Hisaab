# Hey Hisaab Wake Word + Vertex Location Split Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Saying "Hey Hisaab" in Chrome starts the existing Gemini Live voice session hands-free, and both Gemini text and Live models work on project `hisaab-516720`.

**Architecture:** A new self-contained ES module `static/wake.js` wraps Chrome's on-device `SpeechRecognition` (`processLocally = true`) and exposes a small controller; `static/app.js` wires it to the existing mic path and adds silence-based auto-stop for wake-started sessions. `app/live.py` gets its own Vertex location setting.

**Tech Stack:** Vanilla JS ES modules (no build step), FastAPI, pytest + Playwright (Chromium).

**Spec:** `docs/superpowers/specs/2026-12-05-hey-hisaab-design.md`

## Global Constraints

- Wake detection is local only: `processLocally = true`; no cloud fallback for wake.
- Committing a sale stays an explicit tap; the wake word never approves anything.
- Toggle is off on every page load; not persisted.
- New UI strings English-only (no ARB/catalog edits; `scripts/generate_localizations.py --check` must stay green).
- No changes to manual (tapped) voice behaviour.
- Baseline to keep: `pytest -q tests` → 64 passed, 5 skipped (with Playwright installed).
- Run tests with `env -u GOOGLE_CLOUD_PROJECT .venv/bin/python -m pytest -q tests` (target `tests/` explicitly).
- Commits happen on branch `feature/hey-hisaab` only after Preetham OKs committing.

## Review Focus

1. Assistant's own spoken reply re-triggering the wake word → recogniser must be stopped while audio plays (`canListen()` false); pinned by `test_canlisten_false_pauses_and_resumes` (Task 2).
2. Wake phrase heard while a sale draft awaits approval → nothing starts; pinned by the same `canListen()` test plus Task 3's `canListen` including `!draft`.
3. Chrome ending a continuous session on its own (silence/timeouts) → controller restarts while armed; pinned by `test_restarts_after_end_while_armed` (Task 2).
4. Microphone permission denied → disarm with a clear message, no restart loop; pinned by `test_not_allowed_error_disarms` (Task 2).
5. Language pack download refused/failed → status `unavailable`, toggle off; pinned by `test_install_failure_reports_unavailable` (Task 2).

---

### Task 1: Separate Vertex location for Gemini Live

**Files:**
- Modify: `app/live.py:15`
- Modify: `.env.example`, `docs/DEVELOPER_GUIDE.md` (variable table)
- Test: `tests/test_live_location.py` (create)

**Interfaces:**
- Produces: `live_location() -> str` in `app/live.py`.

- [ ] **Step 1: Write the failing tests**

```python
from app.live import live_location
def test_live_location_prefers_dedicated_setting(monkeypatch):
    monkeypatch.setenv('GOOGLE_CLOUD_LOCATION','global'); monkeypatch.setenv('GEMINI_LIVE_LOCATION','us-central1')
    assert live_location()=='us-central1'
def test_live_location_falls_back_to_cloud_location(monkeypatch):
    monkeypatch.delenv('GEMINI_LIVE_LOCATION',raising=False); monkeypatch.setenv('GOOGLE_CLOUD_LOCATION','europe-west4')
    assert live_location()=='europe-west4'
def test_live_location_default(monkeypatch):
    monkeypatch.delenv('GEMINI_LIVE_LOCATION',raising=False); monkeypatch.delenv('GOOGLE_CLOUD_LOCATION',raising=False)
    assert live_location()=='us-central1'
```

- [ ] **Step 2: Run** `pytest -q tests/test_live_location.py` → FAIL (ImportError `live_location`).
- [ ] **Step 3: Implement** `live_location()` = `GEMINI_LIVE_LOCATION` or `GOOGLE_CLOUD_LOCATION` or `'us-central1'`; use it in the `genai.Client(...)` call at `app/live.py:15`.
- [ ] **Step 4: Update `.env.example`:** `GOOGLE_CLOUD_LOCATION=global`, add `GEMINI_LIVE_LOCATION=us-central1` below it, `GEMINI_PLANNER_MODEL=gemini-3.5-flash`, with a one-line comment: verified 2026-12-05 — Live model only in us-central1, text models only at global. Add a `GEMINI_LIVE_LOCATION` row to the DEVELOPER_GUIDE variable table.
- [ ] **Step 5: Run** `pytest -q tests` → 67 passed, 5 skipped.
- [ ] **Step 6: Commit** `fix: give Gemini Live its own Vertex location` (after OK).

### Task 2: `static/wake.js` wake-word controller

**Files:**
- Create: `static/wake.js`
- Test: `tests/test_wake.py` (create; Playwright, reuses the `server` fixture pattern from `tests/test_mobile.py` — import it or copy into `tests/conftest.py` and have both files use it)

**Interfaces:**
- Produces:
  - `export function matchesWake(text: string): boolean`
  - `export class WakeWord { constructor({ canListen: () => boolean, onWake: () => void, onStatus: (state: string, message: string) => void, pollMs?: number /*500*/ }); arm(): Promise<boolean>; disarm(): void; get armed(): boolean }`
  - `state` values passed to `onStatus`: `'unsupported' | 'unavailable' | 'downloading' | 'listening' | 'paused' | 'off' | 'error'`.
- Behaviour fixed by spec: constructor = `window.SpeechRecognition || window.webkitSpeechRecognition`; requires static `available`; language `'en-IN'` if `available({langs:['en-IN'],processLocally:true})` isn't `'unavailable'`, else `'en-US'`; `'downloadable'` → `onStatus('downloading')` then `install({langs:[lang],processLocally:true})`, `false` → `'unavailable'`; recogniser `continuous=true`, `interimResults=true`, `processLocally=true`, `lang`; on `end` restart if armed and `canListen()`; `error.error==='not-allowed'` → disarm + `'error'`; `'service-not-allowed'` → `'unavailable'`; poll `canListen()` every `pollMs`, stop recogniser + `'paused'` when false, restart + `'listening'` when true; on a matching result: stop recogniser, call `onWake()` once (ignore further results until restarted).
- Matcher: normalise to lower case, replace non-letters with spaces, collapse spaces; match `(hey|hi|hay|he|a) (hisaab|hisab|hisaap|hisap|hissab|his ab|his aab|he saab|hi saab|he sab)` as whole words anywhere in the text.

- [ ] **Step 1: Write the failing tests.** An init script installs a fake `SpeechRecognition` class on `window` (records instances, `start/stop/abort` counts, settable `available`/`install` results, and a helper `window.__emit(text)` that dispatches an `onresult` with that transcript, `window.__end()`, `window.__error(code)`). Tests `import('/assets/wake.js')` via `page.evaluate`.

```python
def test_matches_wake_variants(page):  # evaluate matchesWake over cases
    yes=['Hey Hisaab','hey hisab','Hi Hisaab.','hey he saab likho do kilo','okay HEY HISAAB']
    no=['hisaab kitab','hey there','','his','hey sab kuch']
    # assert all True for yes, all False for no
def test_unsupported_browser_reports_unsupported(page): ...  # no SpeechRecognition → arm() False, last state 'unsupported'
def test_downloadable_installs_then_listens(page): ...       # available→'downloadable', install→true: states include 'downloading' then 'listening'; instance.processLocally is True, continuous True, lang 'en-IN'
def test_falls_back_to_en_us(page): ...                      # en-IN 'unavailable', en-US 'available' → lang 'en-US'
def test_install_failure_reports_unavailable(page): ...      # install→false → arm() False, state 'unavailable', armed False
def test_wake_fires_once_and_stops(page): ...                # __emit('hey hisaab') twice → onWake count 1, stop/abort called
def test_canlisten_false_pauses_and_resumes(page): ...       # canListen false → 'paused' and stopped within 1s; true → 'listening' and started again
def test_restarts_after_end_while_armed(page): ...           # __end() → start count increments
def test_not_allowed_error_disarms(page): ...                # __error('not-allowed') → armed False, state 'error', no further starts
```

- [ ] **Step 2: Run** `pytest -q tests/test_wake.py` → FAIL (404 for `/assets/wake.js`).
- [ ] **Step 3: Implement `static/wake.js`** to the interface above. Readable formatting (not minified).
- [ ] **Step 4: Run** `pytest -q tests/test_wake.py` → all pass; `pytest -q tests` → no regressions.
- [ ] **Step 5: Commit** `feat: add on-device Hey Hisaab wake-word controller` (after OK).

### Task 3: Wire wake word into the Speak screen with hands-free stop

**Files:**
- Modify: `static/index.html` (voice console, after the first `.voice-actions` div)
- Modify: `static/app.js` (import; `canListen`; toggle handler; `onWake`; level handler in `$("mic").onclick`; `stopRecording`; `init` after config; `lock`)
- Modify: `static/style.css` (`.wake-row`, pressed state)
- Modify: `static/sw.js` (add `'/assets/wake.js'` to `SHELL`; `CACHE='hisaab-shell-v17'`)
- Test: `tests/test_wake.py` (add)

**Interfaces:**
- Consumes: `WakeWord`, states from Task 2.
- Produces (DOM): `#wakeToggle` (button, `aria-pressed`), `#wakeStatus` (`role=status`).
- Constants in `app.js`: `WAKE_SPEECH_LEVEL = 0.02`, `WAKE_SILENCE_MS = 1500`, `WAKE_NO_SPEECH_MS = 8000`.

- [ ] **Step 1: Write the failing tests** (Chromium launched with `--use-fake-ui-for-media-stream`, `--use-fake-device-for-media-stream`, and for the silence test `--use-file-for-fake-audio-capture=<wav>`; the wav is written in `tmp_path` with Python's `wave` module: 0.6 s of 440 Hz tone at 0.5 amplitude then 3 s of zeros, 16 kHz mono 16-bit).

```python
def test_toggle_disabled_without_assistant(server): ...  # default config (cloud off): #wakeToggle disabled, #wakeStatus contains 'assistant'
def test_wake_starts_hands_free_listening(server): ...   # route /api/config → cloud_configured True; fake SR 'available'; click #wakeToggle → aria-pressed 'true', #wakeStatus contains 'Hey Hisaab'; __emit('hey hisaab') → page shows #page-voice, #liveLabel 'LISTENING'
def test_hands_free_stops_after_silence(server, tmp_path): ...  # same + wav: after wake, within 10 s #liveLabel no longer 'LISTENING' and #stop disabled
def test_manual_mic_does_not_auto_stop(server, tmp_path): ...   # same wav, click #mic (not wake): after 4 s #liveLabel still 'LISTENING'
```

- [ ] **Step 2: Run** `pytest -q tests/test_wake.py` → new tests FAIL (`#wakeToggle` missing).
- [ ] **Step 3: Markup + styles.** `<div class="wake-row"><button id="wakeToggle" class="stop-btn" type="button" aria-pressed="false" disabled>Hey Hisaab</button><span id="wakeStatus" role="status">Connect the assistant to use Hey Hisaab.</span></div>`.
- [ ] **Step 4: Wire in `app.js`.**
  - `canListen = () => cloud && navigator.onLine && !draft && !recording && !connecting && !replaying && !stopping && !playing.length && !$("orb").classList.contains("processing") && document.visibilityState === "visible" && !$("main").hidden`.
  - `onWake`: `navigate("voice"); handsFree = true; $("mic").click()`.
  - `onStatus` → `#wakeStatus` text and `aria-pressed` (true for `listening`/`paused`/`downloading`). Messages: listening "Listening for “Hey Hisaab”", paused "Hey Hisaab paused", downloading "Downloading speech pack…", unsupported "Hey Hisaab needs Chrome", unavailable "On-device speech isn't available in this browser", error "Microphone permission is needed for Hey Hisaab", off "Hey Hisaab is off".
  - Toggle click: armed → `disarm()`, else `arm()`. In `init()` after config: `#wakeToggle.disabled = !cloud`; when enabled, status "Hey Hisaab is off". `lock()` calls `disarm()`.
  - Level handler (only when `handsFree`): first level ≥ `WAKE_SPEECH_LEVEL` marks speech heard; after speech, continuous levels below it for `WAKE_SILENCE_MS` → `stopRecording()`; no speech within `WAKE_NO_SPEECH_MS` of start → `stopRecording()`. `stopRecording()` and `lock()` reset `handsFree = false` and the timers.
- [ ] **Step 5: Service worker** — add `/assets/wake.js`, bump to `hisaab-shell-v17`.
- [ ] **Step 6: Run** `pytest -q tests` → all pass; `python scripts/generate_localizations.py --check` → no output.
- [ ] **Step 7: Manual check (Preetham, real mic, Chrome):** start app with `.env`, Speak tab → toggle → say "Hey Hisaab" → speak "what is my stock" → stops after quiet, reply plays, toggle resumes listening. Tune `WAKE_SPEECH_LEVEL` if it stops too early/late.
- [ ] **Step 8: Commit** `feat: start voice assistant hands-free with Hey Hisaab` (after OK).
