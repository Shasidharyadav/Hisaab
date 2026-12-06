"""Hey Hisaab wake word: controller behaviour against a scripted SpeechRecognition stand-in.

Real speech cannot run in CI, so the browser's recogniser is replaced by FAKE_SR, which
records how the controller drives it and lets tests emit transcripts, ends and errors.
"""
import pytest
pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright

FAKE_SR = """
window.__sr = {instances: [], starts: 0, stops: 0, availCalls: [], installCalls: [],
               avail: {'en-IN': 'available', 'en-US': 'available'}, install: true, current: null};
class FakeSR {
  constructor() {
    this.continuous = false; this.interimResults = false; this.processLocally = false;
    this.lang = ''; this.running = false;
    __sr.instances.push(this); __sr.current = this;
  }
  start() {
    if (this.running) throw new DOMException('already started', 'InvalidStateError');
    this.running = true; __sr.starts++; __sr.current = this;
  }
  stop() {
    if (!this.running) return;
    this.running = false; __sr.stops++;
    setTimeout(() => this.onend && this.onend(), 0);
  }
  abort() { this.stop(); }
  static available(o) { __sr.availCalls.push(o); return Promise.resolve(__sr.avail[o.langs[0]] ?? 'unavailable'); }
  static install(o) {
    __sr.installCalls.push(o);
    if (__sr.installByLang && o.langs[0] in __sr.installByLang) return Promise.resolve(__sr.installByLang[o.langs[0]]);
    if (__sr.deferInstall) return new Promise((resolve) => { __sr.resolveInstall = resolve; });
    return Promise.resolve(__sr.install);
  }
}
window.SpeechRecognition = FakeSR;
delete window.webkitSpeechRecognition;
window.__emit = (text) => {
  const r = __sr.current; const results = [[{transcript: text, confidence: 0.9}]];
  results[0].isFinal = true;
  r.onresult && r.onresult({resultIndex: 0, results});
};
window.__end = () => { const r = __sr.current; r.running = false; r.onend && r.onend(); };
window.__error = (code) => {
  const r = __sr.current; r.onerror && r.onerror({error: code});
  r.running = false; r.onend && r.onend();
};
"""

NO_SR = "delete window.SpeechRecognition; delete window.webkitSpeechRecognition;"

# Creates a controller on window.__w whose canListen is driven by window.__can.
MAKE = """async () => {
  const m = await import('/assets/wake.js');
  window.__states = []; window.__wakes = 0; window.__can = true;
  window.__w = new m.WakeWord({
    canListen: () => window.__can,
    onWake: () => { window.__wakes++; },
    onStatus: (state, message) => window.__states.push(state),
    pollMs: 50,
  });
}"""


@pytest.fixture(scope='module')
def pw():
    with sync_playwright() as playwright:
        yield playwright


@pytest.fixture(scope='module')
def browser(pw):
    b = pw.chromium.launch()
    yield b
    b.close()


def open_page(browser, server, script=FAKE_SR):
    page = browser.new_page()
    page.add_init_script(script)
    page.goto(server + '/healthz')
    return page


def test_matches_wake_variants(browser, server):
    page = open_page(browser, server)
    yes = ['Hey Hisaab', 'hey hisab', 'Hi Hisaab.', 'hey he saab likho do kilo', 'okay HEY HISAAB']
    no = ['hisaab kitab', 'hey there', '', 'his', 'hey sab kuch', 'make a hisaab', 'uska he hisab']
    got = page.evaluate("""async ([yes, no]) => {
      const {matchesWake} = await import('/assets/wake.js');
      return [yes.map(matchesWake), no.map(matchesWake)];
    }""", [yes, no])
    assert got == [[True] * len(yes), [False] * len(no)]


def test_unsupported_browser_reports_unsupported(browser, server):
    page = open_page(browser, server, NO_SR)
    page.evaluate(MAKE)
    assert page.evaluate('window.__w.arm()') is False
    assert page.evaluate('window.__states.at(-1)') == 'unsupported'
    assert page.evaluate('window.__w.armed') is False


def test_downloadable_installs_then_listens(browser, server):
    page = open_page(browser, server)
    page.evaluate("__sr.avail['en-IN'] = 'downloadable'; __sr.avail['en-US'] = 'downloadable'")
    page.evaluate(MAKE)
    assert page.evaluate('window.__w.arm()') is True
    states = page.evaluate('window.__states')
    assert 'downloading' in states and states.index('downloading') < states.index('listening')
    assert page.evaluate('__sr.installCalls') == [{'langs': ['en-IN'], 'processLocally': True}]
    rec = page.evaluate('({p: __sr.current.processLocally, c: __sr.current.continuous, i: __sr.current.interimResults, l: __sr.current.lang, r: __sr.current.running})')
    assert rec == {'p': True, 'c': True, 'i': True, 'l': 'en-IN', 'r': True}


def test_falls_back_to_en_us(browser, server):
    page = open_page(browser, server)
    page.evaluate("__sr.avail['en-IN'] = 'unavailable'")
    page.evaluate(MAKE)
    assert page.evaluate('window.__w.arm()') is True
    assert page.evaluate('__sr.current.lang') == 'en-US'


def test_falls_back_to_en_us_when_en_in_install_fails(browser, server):
    page = open_page(browser, server)
    page.evaluate("__sr.avail['en-IN'] = 'downloadable'; __sr.avail['en-US'] = 'downloadable'; __sr.installByLang = {'en-IN': false, 'en-US': true}")
    page.evaluate(MAKE)
    assert page.evaluate('window.__w.arm()') is True
    assert page.evaluate('__sr.current.lang') == 'en-US'
    assert page.evaluate('__sr.installCalls.map(c => c.langs[0])') == ['en-IN', 'en-US']


def test_prefers_an_installed_language_over_downloading(browser, server):
    page = open_page(browser, server)
    page.evaluate("__sr.avail['en-IN'] = 'downloadable'; __sr.avail['en-US'] = 'available'")
    page.evaluate(MAKE)
    assert page.evaluate('window.__w.arm()') is True
    assert page.evaluate('__sr.current.lang') == 'en-US'
    assert page.evaluate('__sr.installCalls') == []


def test_install_failure_reports_unavailable(browser, server):
    page = open_page(browser, server)
    page.evaluate("__sr.avail['en-IN'] = 'downloadable'; __sr.avail['en-US'] = 'unavailable'; __sr.install = false")
    page.evaluate(MAKE)
    assert page.evaluate('window.__w.arm()') is False
    assert page.evaluate('window.__states.at(-1)') == 'unavailable'
    assert page.evaluate('window.__w.armed') is False
    assert page.evaluate('__sr.starts') == 0


def test_wake_fires_once_and_stops(browser, server):
    page = open_page(browser, server)
    page.evaluate(MAKE)
    page.evaluate('window.__w.arm()')
    page.evaluate("__emit('hey hisaab'); __emit('hey hisaab')")
    assert page.evaluate('window.__wakes') == 1
    assert page.evaluate('__sr.stops') >= 1
    assert page.evaluate('__sr.current.running') is False


def test_canlisten_false_pauses_and_resumes(browser, server):
    page = open_page(browser, server)
    page.evaluate(MAKE)
    page.evaluate('window.__w.arm()')
    page.evaluate('window.__can = false')
    page.wait_for_function("window.__states.at(-1) === 'paused' && !__sr.current.running", timeout=1000)
    starts = page.evaluate('__sr.starts')
    page.evaluate("__emit('hey hisaab')")  # stale result while paused must not wake
    assert page.evaluate('window.__wakes') == 0
    page.evaluate('window.__can = true')
    page.wait_for_function(f"window.__states.at(-1) === 'listening' && __sr.starts > {starts} && __sr.current.running", timeout=1000)


def test_restarts_after_end_while_armed(browser, server):
    page = open_page(browser, server)
    page.evaluate(MAKE)
    page.evaluate('window.__w.arm()')
    starts = page.evaluate('__sr.starts')
    page.evaluate('__end()')
    page.wait_for_function(f'__sr.starts > {starts} && __sr.current.running', timeout=1000)


def test_not_allowed_error_disarms(browser, server):
    page = open_page(browser, server)
    page.evaluate(MAKE)
    page.evaluate('window.__w.arm()')
    starts = page.evaluate('__sr.starts')
    page.evaluate("__error('not-allowed')")
    page.wait_for_timeout(300)
    assert page.evaluate('window.__w.armed') is False
    assert page.evaluate('window.__states.at(-1)') == 'error'
    assert page.evaluate('__sr.starts') == starts


def test_disarm_cancels_pending_arm(browser, server):
    page = open_page(browser, server)
    page.evaluate("__sr.avail['en-IN'] = 'downloadable'; __sr.avail['en-US'] = 'downloadable'; __sr.deferInstall = true")
    page.evaluate(MAKE)
    page.evaluate('window.__armed = window.__w.arm(); 0')
    page.wait_for_function('typeof __sr.resolveInstall === "function"', timeout=3000)
    assert page.evaluate('window.__w.arming') is True
    page.evaluate('window.__w.disarm()')
    page.evaluate('__sr.resolveInstall(true)')
    page.evaluate('window.__armed.then(v => { window.__armResult = v; })')
    page.wait_for_function('window.__armResult !== undefined', timeout=2000)
    assert page.evaluate('window.__armResult') is False
    page.wait_for_timeout(200)
    assert page.evaluate('window.__w.armed') is False
    assert page.evaluate('__sr.starts') == 0
    assert page.evaluate('window.__states.at(-1)') == 'off'


def test_concurrent_arm_creates_one_recognizer(browser, server):
    page = open_page(browser, server)
    page.evaluate("__sr.avail['en-IN'] = 'downloadable'; __sr.avail['en-US'] = 'downloadable'; __sr.deferInstall = true")
    page.evaluate(MAKE)
    page.evaluate('window.__a = window.__w.arm(); window.__b = window.__w.arm(); 0')
    page.wait_for_function('typeof __sr.resolveInstall === "function"', timeout=3000)
    page.evaluate('__sr.resolveInstall(true)')
    page.evaluate('Promise.all([window.__a, window.__b]).then(v => { window.__ab = v; })')
    page.wait_for_function('window.__ab', timeout=2000)
    assert page.evaluate('window.__ab') == [True, True]
    assert page.evaluate('__sr.instances.length') == 1
    assert page.evaluate('__sr.installCalls.length') == 1


def test_stale_end_does_not_silence_new_recognizer(browser, server):
    page = open_page(browser, server)
    page.evaluate(MAKE)
    page.evaluate('window.__w.arm()')
    page.evaluate('window.__old = __sr.current; window.__oldEnd = __old.onend; __old.onend = null')
    page.evaluate('window.__w.disarm()')
    page.evaluate('window.__w.arm()')
    page.evaluate('window.__oldEnd()')  # the aborted recogniser's end event arrives late
    page.evaluate("__emit('hey hisaab')")
    assert page.evaluate('window.__wakes') == 1


def test_disarm_stops_and_reports_off(browser, server):
    page = open_page(browser, server)
    page.evaluate(MAKE)
    page.evaluate('window.__w.arm()')
    page.evaluate('window.__w.disarm()')
    page.wait_for_timeout(200)
    assert page.evaluate('__sr.current.running') is False
    assert page.evaluate('window.__states.at(-1)') == 'off'
    assert page.evaluate('window.__w.armed') is False


# ---- Speak screen integration -------------------------------------------------

CLOUD_CONFIG = {'cloud_configured': True, 'local_only': True, 'authentication_required': False, 'capabilities': {}}


def tone_then_silence(path, tone_s=0.6, silence_s=3.0, rate=16000):
    """A looping fake-microphone file: a loud tone (speech stand-in) followed by silence."""
    import math, struct, wave
    frames = [int(16000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(int(tone_s * rate))]
    frames += [0] * int(silence_s * rate)
    with wave.open(path if hasattr(path, 'write') else str(path), 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(struct.pack('<%dh' % len(frames), *frames))
    return path


def speak_page(pw, server, wav=None, cloud=True):
    args = ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream']
    if wav: args.append(f'--use-file-for-fake-audio-capture={wav}')
    browser = pw.chromium.launch(args=args)
    context = browser.new_context(permissions=['microphone'])
    page = context.new_page()
    page.add_init_script(FAKE_SR)
    if cloud: page.route('**/api/config', lambda route: route.fulfill(json=CLOUD_CONFIG))
    # A scripted, healthy Live socket: the local test server has no cloud settings, so its real /ws/live
    # closes with an error at a load-dependent moment and flips LISTENING to DISCONNECTED mid-test.
    if cloud: page.route_web_socket('**/ws/live', lambda ws: ws.send('{"type": "ready"}'))
    page.goto(server)
    page.locator('[data-nav=voice]').click()
    return browser, page


def test_toggle_disabled_without_assistant(pw, server):
    from playwright.sync_api import expect
    browser, page = speak_page(pw, server, cloud=False)
    expect(page.locator('#wakeToggle')).to_be_disabled()
    expect(page.locator('#wakeStatus')).to_contain_text('assistant')
    browser.close()


def test_wake_starts_hands_free_listening(pw, server, tmp_path):
    from playwright.sync_api import expect
    browser, page = speak_page(pw, server, tone_then_silence(tmp_path / 'mic.wav'))
    page.locator('[data-nav=home]').click()
    page.locator('[data-nav=voice]').click()
    expect(page.locator('#wakeToggle')).to_be_enabled()
    page.locator('#wakeToggle').click()
    expect(page.locator('#wakeToggle')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('#wakeStatus')).to_contain_text('Hey Hisaab')
    page.locator('[data-nav=home]').click()
    page.wait_for_function('__sr.current && __sr.current.running')
    page.evaluate("__emit('hey hisaab')")
    expect(page.locator('#page-voice')).to_be_visible()
    expect(page.locator('#liveLabel')).to_have_text('LISTENING', timeout=15000)
    assert page.evaluate('__sr.current.running') is False
    browser.close()


def test_hands_free_stops_after_silence(pw, server, tmp_path):
    from playwright.sync_api import expect
    browser, page = speak_page(pw, server, tone_then_silence(tmp_path / 'mic.wav'))
    page.locator('#wakeToggle').click()
    page.wait_for_function('__sr.current && __sr.current.running')
    page.evaluate("__emit('hey hisaab')")
    expect(page.locator('#liveLabel')).to_have_text('LISTENING', timeout=15000)
    expect(page.locator('#liveLabel')).not_to_have_text('LISTENING', timeout=10000)
    expect(page.locator('#stop')).to_be_disabled()
    browser.close()


def test_manual_mic_does_not_auto_stop(pw, server, tmp_path):
    from playwright.sync_api import expect
    browser, page = speak_page(pw, server, tone_then_silence(tmp_path / 'mic.wav'))
    page.locator('#mic').click()
    expect(page.locator('#liveLabel')).to_have_text('LISTENING', timeout=15000)
    page.wait_for_timeout(4000)
    expect(page.locator('#liveLabel')).to_have_text('LISTENING')
    browser.close()


def test_wake_pauses_during_read_aloud(pw, server, tmp_path):
    import base64, io
    from playwright.sync_api import expect
    buf = io.BytesIO()
    tone_then_silence(buf, tone_s=3.0, silence_s=0.0)
    config = dict(CLOUD_CONFIG, capabilities={'tts': True})
    browser, page = speak_page(pw, server, cloud=False)
    page.route('**/api/config', lambda route: route.fulfill(json=config))
    page.route('**/api/agent/speak', lambda route: route.fulfill(json={'data': base64.b64encode(buf.getvalue()).decode()}))
    page.reload()
    page.locator('[data-nav=voice]').click()
    page.locator('#wakeToggle').click()
    page.wait_for_function('__sr.current && __sr.current.running')
    page.evaluate("document.getElementById('reply').textContent = 'Today you sold rice.'")
    page.locator('#readReply').click()
    page.wait_for_function('!__sr.current.running', timeout=2000)
    expect(page.locator('#wakeStatus')).to_contain_text('paused')
    browser.close()


def test_wake_pauses_while_typed_request_runs(pw, server):
    from playwright.sync_api import expect
    browser, page = speak_page(pw, server)
    page.locator('#wakeToggle').click()
    page.wait_for_function('__sr.current && __sr.current.running')
    page.evaluate("document.getElementById('command').dataset.busy = '1'")
    page.wait_for_function('!__sr.current.running', timeout=2000)
    expect(page.locator('#wakeStatus')).to_contain_text('paused')
    browser.close()


def test_toggle_cancels_pack_download(pw, server):
    from playwright.sync_api import expect
    browser, page = speak_page(pw, server)
    page.evaluate("__sr.avail['en-IN'] = 'downloadable'; __sr.avail['en-US'] = 'downloadable'; __sr.deferInstall = true")
    page.locator('#wakeToggle').click()
    expect(page.locator('#wakeStatus')).to_contain_text('Downloading')
    page.locator('#wakeToggle').click()
    expect(page.locator('#wakeToggle')).to_have_attribute('aria-pressed', 'false')
    page.evaluate('__sr.resolveInstall(true)')
    page.wait_for_timeout(700)
    assert page.evaluate('__sr.starts') == 0
    expect(page.locator('#wakeStatus')).to_contain_text('off')
    browser.close()


def test_wake_pauses_while_a_sheet_is_open(pw, server):
    from playwright.sync_api import expect
    browser, page = speak_page(pw, server)
    page.locator('#wakeToggle').click()
    page.wait_for_function('__sr.current && __sr.current.running')
    page.locator('[data-sheet=offline]').first.click()
    expect(page.locator('#sheet-offline')).to_be_visible()
    page.wait_for_function('!__sr.current.running', timeout=2000)
    expect(page.locator('#wakeStatus')).to_contain_text('paused')
    page.locator('[data-close=offline]').click()
    page.wait_for_function('__sr.current.running', timeout=2000)
    expect(page.locator('#wakeStatus')).to_contain_text('Hey Hisaab')
    expect(page.locator('#wakeStatus')).not_to_contain_text('paused')
    browser.close()
