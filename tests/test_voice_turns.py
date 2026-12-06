"""Voice turn UX against a scripted /ws/live server: one reply bubble per turn, no stuck processing."""
import json
import re
import pytest
pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright, expect

CLOUD_CONFIG = {'cloud_configured': True, 'local_only': True, 'authentication_required': False, 'capabilities': {}}
SKIP_SETUP = "localStorage.setItem('hisaab-setup-skipped:local-local','1')"


def open_voice(pw, server, on_socket):
    browser = pw.chromium.launch(args=['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'])
    page = browser.new_context(permissions=['microphone']).new_page()
    page.add_init_script(SKIP_SETUP)
    page.route('**/api/config', lambda route: route.fulfill(json=CLOUD_CONFIG))
    page.route_web_socket('**/ws/live', on_socket)
    return browser, page


def test_each_voice_turn_gets_its_own_reply_bubble(server):
    def on_socket(ws):
        ws.send(json.dumps({'type': 'ready'}))
        for text in ('First answer.', 'Second answer.'):
            ws.send(json.dumps({'type': 'output_transcription', 'text': text}))
            ws.send(json.dumps({'type': 'turn_complete', 'metric': {}}))
    with sync_playwright() as pw:
        browser, page = open_voice(pw, server, on_socket)
        page.goto(server)
        page.locator('[data-nav=voice]').click()
        page.locator('#mic').click()
        replies = page.locator('#transcript .message.agent')
        expect(replies).to_have_count(2)
        expect(replies.nth(0)).to_contain_text('First answer.')
        expect(replies.nth(0)).not_to_contain_text('Second answer.')
        browser.close()


def test_processing_resets_when_no_answer_arrives(server):
    def on_socket(ws):
        ws.send(json.dumps({'type': 'ready'}))
        ws.on_message(lambda message: None)  # never answers
    with sync_playwright() as pw:
        browser, page = open_voice(pw, server, on_socket)
        page.clock.install()
        page.goto(server)
        page.locator('[data-nav=voice]').click()
        page.locator('#mic').click()
        expect(page.locator('#liveLabel')).to_have_text('LISTENING')
        page.locator('#stop').click()
        expect(page.locator('#liveLabel')).to_have_text('PROCESSING')
        page.clock.fast_forward(31_000)
        expect(page.locator('#liveLabel')).not_to_have_text('PROCESSING')
        expect(page.locator('#voiceStatus')).to_contain_text('No answer')
        expect(page.locator('#mic')).to_be_enabled()
        browser.close()


QUEUE_ONE_RECORDING = """() => new Promise((resolve, reject) => {
  const req = indexedDB.open('hisaab-audio-local-local', 1);
  req.onupgradeneeded = () => req.result.createObjectStore('queue', {keyPath: 'id'});
  req.onsuccess = () => {
    const tx = req.result.transaction('queue', 'readwrite');
    tx.objectStore('queue').put({id: 'q1', created: Date.now(), pcm: new Blob([new Uint8Array(6400)])});
    tx.oncomplete = () => { req.result.close(); resolve(); };
    tx.onerror = () => reject(tx.error);
  };
  req.onerror = () => reject(req.error);
})"""


END_AUDIO = '{"type":"end_audio"}'


def test_queued_replay_resets_when_no_answer_arrives(server):
    seen = []
    def on_socket(ws):
        ws.send(json.dumps({'type': 'ready'}))
        ws.on_message(lambda message: seen.append(message))  # never answers
    with sync_playwright() as pw:
        browser, page = open_voice(pw, server, on_socket)
        page.clock.install()
        page.goto(server)
        page.evaluate(QUEUE_ONE_RECORDING)
        page.reload()
        page.locator('[data-nav=voice]').click()
        page.locator('[data-sheet=offline]').first.click()
        process = page.locator('#queue button.primary')
        expect(process).to_be_enabled()
        process.click()
        for _ in range(50):
            if END_AUDIO in seen: break
            page.clock.run_for(200)
        assert END_AUDIO in seen
        page.locator('[data-close=offline]').click()
        page.clock.fast_forward(31_000)
        expect(page.locator('#voiceStatus')).to_contain_text('No answer')
        page.locator('#mic').click()  # the replay no longer blocks a new request
        expect(page.locator('#liveLabel')).to_have_text('LISTENING')
        browser.close()


def test_each_typed_request_gets_its_own_bubbles(server):
    replies = iter(['First answer.', 'Second answer.'])
    def stream(route):
        result = {'reply': next(replies), 'observations': [], 'workflow': None, 'draft': None}
        route.fulfill(content_type='application/x-ndjson', body=json.dumps({'type': 'result', 'data': result}) + '\n')
    with sync_playwright() as pw:
        browser, page = open_voice(pw, server, lambda ws: None)
        page.route('**/api/agent/command/stream', stream)
        page.goto(server)
        page.locator('[data-nav=voice]').click()
        for text in ('Show stock.', 'Show credit.'):
            page.locator('#instruction').fill(text)
            page.locator('#instruction').press('Enter')
            expect(page.locator('#reply')).not_to_have_text('Looking into that…')
            expect(page.locator('#command')).not_to_have_attribute('data-busy', '1')
        mine = page.locator('#transcript .message.user')
        expect(mine).to_have_count(2)
        expect(mine.nth(0)).to_have_text(re.compile('Show stock.$'))
        expect(mine.nth(1)).to_have_text(re.compile('Show credit.$'))
        answers = page.locator('#transcript .message.agent')
        expect(answers).to_have_count(2)
        expect(answers.nth(0)).to_have_text(re.compile('First answer.$'))
        expect(answers.nth(1)).to_have_text(re.compile('Second answer.$'))
        # The answer is shown once (as a bubble), not again in the reply panel right below it.
        expect(page.locator('#reply')).not_to_contain_text('Second answer.')
        expect(page.locator('#reply')).to_have_attribute('data-latest', 'Second answer.')
        browser.close()
