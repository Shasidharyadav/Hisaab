"""'Undo Ravi's last sale' by chat or voice opens the existing Undo dialog; the owner still confirms.

The assistant and void endpoints are mocked with page.route / route_web_socket.
"""
import json
import re
import pytest
pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright, expect

SKIP_SETUP = "localStorage.setItem('hisaab-setup-skipped:local-local','1')"
CLOUD_CONFIG = {'cloud_configured': True, 'local_only': True, 'authentication_required': False, 'capabilities': {}}
CANDIDATE = {'sale_id': 's9', 'customer': 'Ravi', 'summary': 'Rice 2 kg', 'total': 12000, 'credit': 12000}


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as pw:
        b = pw.chromium.launch(args=['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'])
        yield b
        b.close()


def open_page(browser, server):
    page = browser.new_context(permissions=['microphone'], service_workers='block').new_page()
    page.add_init_script(SKIP_SETUP)
    page.errors = []
    page.on('pageerror', lambda e: page.errors.append(str(e)))
    page.route('**/api/config', lambda route: route.fulfill(json=CLOUD_CONFIG))
    page.voids = []

    def void(route):
        page.voids.append(json.loads(route.request.post_data))
        route.fulfill(json={'sale_id': 's9', 'voided': True, 'credit_reversed': 12000, 'restored': []})

    page.route('**/api/sales/s9/void', void)
    return page


def test_typed_undo_request_opens_undo_dialog_and_owner_confirms(browser, server):
    page = open_page(browser, server)
    result = {'reply': 'Found Ravi’s last sale. Confirm the undo in the app.', 'observations': [],
              'workflow': None, 'draft': None, 'undo_candidate': CANDIDATE}
    page.route('**/api/agent/command/stream', lambda route: route.fulfill(
        content_type='application/x-ndjson', body=json.dumps({'type': 'result', 'data': result}) + '\n'))
    page.goto(server)
    page.locator('[data-nav=voice]').click()
    page.locator('#instruction').fill("Undo Ravi's last sale")
    page.locator('#instruction').press('Enter')
    sheet = page.locator('#sheet-undoSale')
    expect(sheet).to_be_visible()
    expect(sheet).to_contain_text('Ravi')
    expect(sheet).to_contain_text('₹120.00')
    expect(sheet).to_contain_text('Rice 2 kg')
    assert page.voids == []  # opening the dialog never voids; the owner must confirm
    page.get_by_label('Reason').fill('Customer returned it')
    page.locator('#undoSaleConfirm').click()
    expect(sheet).to_be_hidden()
    assert len(page.voids) == 1 and page.voids[0]['reason'] == 'Customer returned it'
    expect(page.locator('#notice')).to_contain_text('Sale undone')
    assert page.errors == []


def test_voice_undo_candidate_opens_undo_dialog(browser, server):
    page = open_page(browser, server)

    def on_socket(ws):
        ws.send(json.dumps({'type': 'ready'}))
        ws.send(json.dumps({'type': 'output_transcription', 'text': 'Confirm the undo in the app.'}))
        ws.send(json.dumps({'type': 'undo_candidate', 'turn_index': 1, 'data': CANDIDATE}))
        ws.send(json.dumps({'type': 'turn_complete', 'metric': {}}))

    page.route_web_socket('**/ws/live', on_socket)
    page.goto(server)
    page.locator('[data-nav=voice]').click()
    page.locator('#mic').click()
    sheet = page.locator('#sheet-undoSale')
    expect(sheet).to_be_visible()
    expect(sheet).to_contain_text('Ravi')
    assert page.voids == []
    page.get_by_role('button', name='Keep sale').click()
    expect(sheet).to_be_hidden()
    assert page.voids == [] and page.errors == []
