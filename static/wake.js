// "Hey Hisaab" wake word, detected on the device with Chrome's on-device speech
// recognition (processLocally = true). No audio leaves the device for detection.
// See docs/superpowers/specs/2026-12-05-hey-hisaab-design.md.

const WAKE_PATTERN =
  /\b(?:hey|hi|hay) (?:hisaab|hisab|hisaap|hisap|hissab|his ab|his aab|he saab|hi saab|he sab)\b/;

// After a wake, give the app time to start its own recording before listening again.
const WAKE_COOLDOWN_MS = 2000;

export function matchesWake(text) {
  const normalized = String(text ?? "")
    .toLowerCase()
    .replace(/[^a-z]+/g, " ")
    .trim();
  return WAKE_PATTERN.test(normalized);
}

function recognizerClass() {
  return window.SpeechRecognition || window.webkitSpeechRecognition || null;
}

export class WakeWord {
  #canListen;
  #onWake;
  #onStatus;
  #pollMs;
  #recognizer = null;
  #armed = false;
  #running = false;
  #timer = null;
  #cooldownUntil = 0;
  #state = null;
  #arming = null;
  #generation = 0;

  constructor({ canListen, onWake, onStatus, pollMs = 500 }) {
    this.#canListen = canListen;
    this.#onWake = onWake;
    this.#onStatus = onStatus;
    this.#pollMs = pollMs;
  }

  get armed() {
    return this.#armed;
  }

  // True while arm() is checking or downloading the language pack.
  get arming() {
    return this.#arming !== null;
  }

  // Call from a click handler: downloading the language pack needs a user gesture.
  // Concurrent calls share one attempt; disarm() cancels a pending one.
  arm() {
    if (this.#armed) return Promise.resolve(true);
    if (!this.#arming) {
      const generation = this.#generation;
      this.#arming = this.#arm(generation).finally(() => {
        this.#arming = null;
      });
    }
    return this.#arming;
  }

  async #arm(generation) {
    const Recognizer = recognizerClass();
    if (!Recognizer || typeof Recognizer.available !== "function") {
      this.#status("unsupported");
      return false;
    }
    let lang;
    try {
      lang = await this.#prepareLanguage(Recognizer);
    } catch {
      lang = null;
    }
    if (generation !== this.#generation) return false;
    if (!lang) {
      this.#status("unavailable");
      return false;
    }
    this.#recognizer = this.#createRecognizer(Recognizer, lang);
    this.#armed = true;
    this.#cooldownUntil = 0;
    this.#timer = setInterval(() => this.#tick(), this.#pollMs);
    this.#tick();
    return true;
  }

  disarm(state = "off") {
    this.#generation++;
    this.#armed = false;
    clearInterval(this.#timer);
    this.#timer = null;
    if (this.#running) this.#stopRecognizer();
    this.#status(state);
  }

  // Prefer a language pack that is already installed; otherwise download one,
  // falling through to the next language if a download is refused or fails.
  async #prepareLanguage(Recognizer) {
    const options = (lang) => ({ langs: [lang], processLocally: true });
    const candidates = [];
    for (const lang of ["en-IN", "en-US"]) {
      const availability = await Recognizer.available(options(lang));
      if (availability === "available") return lang;
      if (availability !== "unavailable") candidates.push(lang);
    }
    for (const lang of candidates) {
      this.#status("downloading");
      if (await Recognizer.install(options(lang))) return lang;
    }
    return null;
  }

  #createRecognizer(Recognizer, lang) {
    const recognizer = new Recognizer();
    recognizer.continuous = true;
    recognizer.interimResults = true;
    recognizer.processLocally = true;
    recognizer.lang = lang;
    // Handlers ignore events from a recogniser this controller has since replaced.
    recognizer.onresult = (event) => {
      if (recognizer !== this.#recognizer || !this.#running) return;
      for (let i = event.resultIndex; i < event.results.length; i++) {
        if (matchesWake(event.results[i][0].transcript)) {
          this.#wake();
          return;
        }
      }
    };
    recognizer.onerror = (event) => {
      if (recognizer !== this.#recognizer) return;
      if (event.error === "not-allowed" || event.error === "audio-capture") {
        this.disarm("error");
      } else if (
        event.error === "service-not-allowed" ||
        event.error === "language-not-supported"
      ) {
        this.disarm("unavailable");
      }
      // Other errors (no-speech, aborted, network) end the session; #tick restarts it.
    };
    // Chrome ends continuous sessions on its own; #tick restarts while armed.
    recognizer.onend = () => {
      if (recognizer !== this.#recognizer) return;
      this.#running = false;
    };
    return recognizer;
  }

  #tick() {
    if (!this.#armed) return;
    const allowed = Date.now() >= this.#cooldownUntil && this.#canListen();
    if (allowed && !this.#running) this.#startRecognizer();
    else if (!allowed && this.#running) this.#stopRecognizer();
    if (!allowed) this.#status("paused");
  }

  #startRecognizer() {
    try {
      this.#recognizer.start();
      this.#running = true;
      this.#status("listening");
    } catch {
      // Still shutting down from the last session; the next tick retries.
    }
  }

  #stopRecognizer() {
    this.#running = false;
    try {
      this.#recognizer.abort();
    } catch {}
  }

  #wake() {
    this.#stopRecognizer();
    this.#cooldownUntil = Date.now() + WAKE_COOLDOWN_MS;
    this.#status("paused");
    this.#onWake();
  }

  #status(state) {
    if (state === this.#state) return;
    this.#state = state;
    this.#onStatus(state);
  }
}
