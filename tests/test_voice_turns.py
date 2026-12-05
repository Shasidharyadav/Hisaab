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
        browser.close()
