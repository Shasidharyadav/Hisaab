"""Credit (udhaar) page: customer list, customer sheet + ledger, credit limits, undo sale, header sign-out.

The ledger, limit and void endpoints are mocked with page.route so these tests run without them.
"""
import json
import os
import re
import pytest
pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright, expect

SKIP_SETUP = "localStorage.setItem('hisaab-setup-skipped:local-local','1')"
UUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')
SHOTS = os.environ.get('HISAAB_SCREENSHOTS')

PRODUCTS = [{'id': 'p1', 'name': 'Rice', 'unit': 'g', 'price': 6000, 'stock': 5000, 'threshold': 1000, 'basis': 1000}]
CUSTOMERS = [
    {'id': 'c1', 'name': 'Asha', 'balance': 50000, 'credit_limit': 100000},
    {'id': 'c2', 'name': 'Bala', 'balance': 150000, 'credit_limit': 100000},
    {'id': 'c3', 'name': 'Chitra', 'balance': 0, 'credit_limit': 0},
    {'id': 'c4', 'name': 'Dev', 'balance': 20000, 'credit_limit': 0},
]
SALE = {'transaction_id': 's1', 'status': 'committed', 'sale': {
    'customer_id': 'c2', 'customer': 'Bala', 'total': 12000, 'cash': 0, 'credit': 12000,
    'items': [{'product_id': 'p1', 'name': 'Rice', 'quantity': 2000, 'unit': 'g', 'amount': 12000}],
    'prior_balance': 138000, 'new_balance': 150000, 'credit_limit': 100000, 'issues': []}}
SUMMARY = {'sale_count': 1, 'total_sales': 12000, 'cash_sales': 0, 'credit_sales': 12000,
           'repayments': 0, 'outstanding': 220000, 'product_count': 1, 'customer_count': 4}
LEDGER = {'customer': CUSTOMERS[1], 'entries': [
    {'at': '2026-12-05T10:30:00+05:30', 'kind': 'sale', 'sale_id': 's1', 'total': 12000, 'cash': 0,
     'credit': 12000, 'summary': 'Rice 2 kg', 'voided': False},
    {'at': '2026-12-04T18:00:00+05:30', 'kind': 'repayment', 'sale_id': None, 'total': 5000, 'cash': 5000,
     'credit': -5000, 'summary': 'Repayment', 'voided': False},
    {'at': '2026-12-03T09:15:00+05:30', 'kind': 'sale', 'sale_id': 's0', 'total': 8000, 'cash': 2000,
     'credit': 6000, 'summary': 'Dal 1 kg', 'voided': True},
]}


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


def open_app(browser, server, *, width=390, sales=(SALE,), customers=CUSTOMERS, config=None):
    page = browser.new_page(viewport={'width': width, 'height': 844}, service_workers='block')
    page.add_init_script(SKIP_SETUP)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.errors = errors
    snapshot = {'products': PRODUCTS, 'customers': [dict(c) for c in customers], 'sales': list(sales), 'events': [], 'movements': []}
    page.snapshot = snapshot
    page.state_requests = []
    def state(route):
        page.state_requests.append(route.request.url)
        route.fulfill(json=snapshot)
    page.route('**/api/state', state)
    page.route(lambda url: '/api/summary' in url, lambda route: route.fulfill(json=SUMMARY))
    if config:
        page.route('**/api/config', lambda route: route.fulfill(json={**route.fetch().json(), **config}))
    page.goto(server)
    expect(page.locator('#metrics')).to_contain_text('₹2,200.00')
    return page


def wait_until(page, check):
    for _ in range(100):
        if check():
            return True
        page.wait_for_timeout(20)
    return False


def no_overflow(page):
    return page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')


def test_credit_list_orders_by_balance_with_badges_and_summary(browser, server):
    page = open_app(browser, server)
    page.locator('[data-nav=credit]').click()
    rows = page.locator('#customers .credit-row')
    expect(rows).to_have_count(4)
    expect(rows.locator('.credit-name')).to_have_text(['Bala', 'Asha', 'Dev', 'Chitra'])
    expect(rows.nth(0)).to_contain_text('₹1,500.00')
    expect(rows.nth(0).locator('.badge-over')).to_have_text('Over limit')
    expect(rows.nth(1).locator('.badge-over')).to_have_count(0)
    expect(rows.nth(1)).to_contain_text('Limit ₹1,000.00')
    expect(rows.nth(2)).to_contain_text('No limit')
    expect(rows.nth(3)).to_contain_text('Settled')
    expect(rows.nth(0)).to_have_attribute('aria-label', re.compile('Bala'))
    expect(page.locator('#outstanding')).to_have_text('₹2,200.00')
    expect(page.locator('#creditDueCount')).to_have_text('3 customers with dues')
    page.locator('#customerSearch').fill('as')
    expect(rows.locator('.credit-name')).to_have_text(['Asha'])
    page.locator('#customerSearch').fill('')
    page.locator('[data-credit-filter=due]').click()
    expect(rows.locator('.credit-name')).to_have_text(['Bala', 'Asha', 'Dev'])
    for width in (320, 430, 1024):
        page.set_viewport_size({'width': width, 'height': 800})
        assert no_overflow(page), width
    if SHOTS:
        page.set_viewport_size({'width': 390, 'height': 844})
        page.screenshot(path=os.path.join(SHOTS, 'credit-list.png'))
    assert not page.errors, page.errors
    page.close()


def test_customer_sheet_shows_ledger_and_actions(browser, server):
    page = open_app(browser, server)
    page.route('**/api/customers/c2/ledger', lambda route: route.fulfill(json=LEDGER))
    page.route('**/api/customers/c3/ledger', lambda route: route.fulfill(
        json={'customer': CUSTOMERS[2], 'entries': []}))
    page.locator('[data-nav=credit]').click()
    page.get_by_role('button', name=re.compile('^Open Bala')).click()
    sheet = page.locator('#sheet-customerDetail')
    expect(sheet).to_be_visible()
    expect(sheet.get_by_role('heading', name='Bala')).to_be_visible()
    expect(page.locator('#detailBalance')).to_have_text('₹1,500.00')
    expect(page.locator('#detailLimit')).to_have_text('₹1,000.00')
    expect(sheet.locator('.badge-over')).to_be_visible()
    entries = page.locator('#customerLedger .ledger-entry')
    expect(entries).to_have_count(3)
    expect(entries.nth(0)).to_contain_text('Rice 2 kg')
    expect(entries.nth(0)).to_contain_text('Credit sale')
    expect(entries.nth(0)).to_contain_text('₹120.00')
    expect(entries.nth(0).get_by_role('button', name=re.compile('Undo sale'))).to_be_visible()
    expect(entries.nth(1)).to_contain_text('Payment')
    expect(entries.nth(1).get_by_role('button')).to_have_count(0)
    expect(entries.nth(2)).to_have_class(re.compile('voided'))
    expect(entries.nth(2)).to_contain_text('Undone')
    expect(entries.nth(2).get_by_role('button')).to_have_count(0)
    page.set_viewport_size({'width': 320, 'height': 740})
    assert sheet.evaluate('d => d.scrollWidth <= d.clientWidth + 1')
    if SHOTS:
        page.screenshot(path=os.path.join(SHOTS, 'customer-sheet-320.png'))
    page.set_viewport_size({'width': 390, 'height': 844})

    page.locator('#detailRepay').click()
    expect(page.locator('#sheet-repay')).to_be_visible()
    expect(page.locator('#repayCustomer')).to_have_value('c2')
    page.locator('#sheet-repay [data-close=repay]').click()

    page.get_by_role('button', name=re.compile('^Open Bala')).click()
    page.locator('#detailSale').click()
    expect(page.locator('#sheet-sale')).to_be_visible()
    expect(page.locator('#saleCustomer')).to_have_value('c2')
    page.locator('#sheet-sale [data-close=sale]').click()

    page.get_by_role('button', name=re.compile('^Open Chitra')).click()
    expect(sheet.get_by_role('heading', name='Chitra')).to_be_visible()
    expect(page.locator('#detailLimit')).to_have_text('No limit')
    expect(page.locator('#customerLedger')).to_contain_text('No credit history yet')
    assert not page.errors, page.errors
    page.close()


def edit_route(page, index, bodies, fail=None):
    """PATCH /api/customers/{id}: record the body, apply it to the mocked state, echo the record."""
    customer = page.snapshot['customers'][index]
    def handler(route):
        if route.request.method != 'PATCH':
            return route.fallback()
        body = json.loads(route.request.post_data)
        bodies.append(body)
        if fail:
            return route.fulfill(status=409, json={'detail': fail})
        customer.update(body)
        public = {k: v for k, v in customer.items() if k != 'phone' or v}
        route.fulfill(json=public)
    page.route('**/api/customers/' + customer['id'], handler)


def test_edit_customer_limit_posts_paise_and_refreshes(browser, server):
    page = open_app(browser, server)
    page.route('**/api/customers/c1/ledger', lambda route: route.fulfill(
        json={'customer': CUSTOMERS[0], 'entries': []}))
    bodies = []
    edit_route(page, 0, bodies)
    page.locator('[data-nav=credit]').click()
    page.get_by_role('button', name=re.compile('^Open Asha')).click()
    page.locator('#editCustomer').click()
    expect(page.locator('#customerEditForm')).to_be_visible()
    expect(page.locator('#editName')).to_have_value('Asha')
    expect(page.locator('#editName')).to_be_focused()
    expect(page.get_by_label('Phone (optional)')).to_have_value('')
    field = page.get_by_label('Credit limit (₹)')
    expect(field).to_have_value('1000')
    field.fill('-5')
    page.locator('#customerEditForm button[type=submit]').click()
    expect(page.locator('#editError')).to_contain_text('valid amount')
    assert bodies == []
    field.fill('2500.50')
    before = len(page.state_requests)
    page.locator('#customerEditForm button[type=submit]').click()
    expect(page.locator('#detailLimit')).to_have_text('₹2,500.50')
    assert bodies == [{'credit_limit': 250050}]  # only the changed field is sent
    expect(page.locator('#notice')).to_contain_text('Credit limit updated')
    expect(page.locator('#customerEditForm')).to_be_hidden()
    assert wait_until(page, lambda: len(page.state_requests) > before)
    expect(page.get_by_role('button', name=re.compile('^Open Asha'))).to_contain_text('Limit ₹2,500.50')
    page.locator('#editCustomer').click()
    page.get_by_label('Credit limit (₹)').fill('')
    page.locator('#customerEditForm button[type=submit]').click()
    expect(page.locator('#detailLimit')).to_have_text('No limit')
    assert bodies[-1] == {'credit_limit': 0}
    assert not page.errors, page.errors
    page.close()


def test_edit_customer_name_and_phone(browser, server):
    page = open_app(browser, server)
    page.route('**/api/customers/c3/ledger', lambda route: route.fulfill(
        json={'customer': CUSTOMERS[2], 'entries': []}))
    bodies = []
    edit_route(page, 2, bodies)
    page.locator('[data-nav=credit]').click()
    page.get_by_role('button', name=re.compile('^Open Chitra')).click()
    sheet = page.locator('#sheet-customerDetail')
    expect(page.locator('#detailPhone')).to_be_hidden()
    page.locator('#editCustomer').click()
    page.get_by_label('Phone (optional)').fill('call me')
    page.locator('#customerEditForm button[type=submit]').click()
    expect(page.locator('#editError')).to_contain_text('Phone')
    assert bodies == []
    page.locator('#editName').fill('  Chitra   Devi ')
    page.get_by_label('Phone (optional)').fill('98450 12345')
    page.locator('#customerEditForm button[type=submit]').click()
    expect(sheet.get_by_role('heading', name='Chitra Devi')).to_be_visible()
    assert bodies == [{'name': 'Chitra Devi', 'phone': '98450 12345'}]
    expect(page.locator('#detailPhone')).to_have_text('98450 12345')
    expect(page.locator('#detailPhone')).to_have_attribute('href', 'tel:9845012345')
    expect(page.locator('#notice')).to_contain_text('Customer details saved')
    expect(page.get_by_role('button', name=re.compile('^Open Chitra Devi'))).to_be_visible()
    # Clearing the phone sends '' and hides it.
    page.locator('#editCustomer').click()
    expect(page.get_by_label('Phone (optional)')).to_have_value('98450 12345')
    page.get_by_label('Phone (optional)').fill('')
    page.locator('#customerEditForm button[type=submit]').click()
    expect(page.locator('#detailPhone')).to_be_hidden()
    assert bodies[-1] == {'phone': ''}
    # Nothing changed: no request, the form just closes.
    page.locator('#editCustomer').click()
    page.locator('#customerEditForm button[type=submit]').click()
    expect(page.locator('#customerEditForm')).to_be_hidden()
    assert len(bodies) == 2
    # A refused rename keeps the form open with the server's reason.
    page.unroute('**/api/customers/c3')
    edit_route(page, 2, bodies, fail='Customer name already exists.')
    page.locator('#editCustomer').click()
    page.locator('#editName').fill('Asha')
    page.locator('#customerEditForm button[type=submit]').click()
    expect(page.locator('#editError')).to_have_text('Customer name already exists.')
    expect(page.locator('#customerEditForm')).to_be_visible()
    expect(sheet.get_by_role('heading', name='Chitra Devi')).to_be_visible()
    page.set_viewport_size({'width': 320, 'height': 740})
    assert sheet.evaluate('d => d.scrollWidth <= d.clientWidth + 1')
    if SHOTS:
        page.screenshot(path=os.path.join(SHOTS, 'customer-edit-320.png'))
    assert not page.errors, page.errors
    page.close()


def test_delete_customer_only_at_zero_balance(browser, server):
    page = open_app(browser, server)
    page.route('**/api/customers/c2/ledger', lambda route: route.fulfill(json=LEDGER))
    page.route('**/api/customers/c3/ledger', lambda route: route.fulfill(
        json={'customer': CUSTOMERS[2], 'entries': []}))
    calls = []
    def delete(route):
        if route.request.method != 'DELETE':
            return route.fallback()
        calls.append(route.request.method)
        page.snapshot['customers'] = [c for c in page.snapshot['customers'] if c['id'] != 'c3']
        route.fulfill(json={'deleted': 'c3'})
    page.route('**/api/customers/c3', delete)
    page.locator('[data-nav=credit]').click()
    page.get_by_role('button', name=re.compile('^Open Bala')).click()
    expect(page.locator('#deleteCustomer')).to_be_disabled()
    expect(page.locator('#deleteHint')).to_have_text('Collect ₹1,500.00 before deleting.')
    page.locator('#sheet-customerDetail [data-close=customerDetail]').click()

    page.get_by_role('button', name=re.compile('^Open Chitra')).click()
    button = page.locator('#deleteCustomer')
    expect(button).to_be_enabled()
    expect(page.locator('#deleteHint')).to_be_hidden()
    button.click()
    confirm = page.locator('#sheet-deleteCustomer')
    expect(confirm).to_be_visible()
    expect(confirm).to_contain_text('Chitra')
    expect(page.locator('#sheet-customerDetail')).to_be_hidden()
    page.get_by_role('button', name='Keep customer').click()
    expect(page.locator('#sheet-customerDetail')).to_be_visible()
    assert calls == []
    button.click()
    before = len(page.state_requests)
    page.locator('#deleteCustomerConfirm').click()
    expect(confirm).to_be_hidden()
    expect(page.locator('#sheet-customerDetail')).to_be_hidden()
    expect(page.locator('#notice')).to_contain_text('Chitra deleted')
    assert calls == ['DELETE']
    assert wait_until(page, lambda: len(page.state_requests) > before)
    expect(page.locator('#customers .credit-name')).to_have_text(['Bala', 'Asha', 'Dev'])
    assert not page.errors, page.errors
    page.close()


def test_delete_customer_refusal_stays_in_dialog(browser, server):
    page = open_app(browser, server)
    page.route('**/api/customers/c3/ledger', lambda route: route.fulfill(
        json={'customer': CUSTOMERS[2], 'entries': []}))
    page.route('**/api/customers/c3', lambda route: route.fulfill(
        status=409, json={'detail': 'Collect or clear the ₹10.00 balance before deleting'})
        if route.request.method == 'DELETE' else route.fallback())
    page.locator('[data-nav=credit]').click()
    page.get_by_role('button', name=re.compile('^Open Chitra')).click()
    page.locator('#deleteCustomer').click()
    page.locator('#deleteCustomerConfirm').click()
    expect(page.locator('#deleteCustomerError')).to_have_text('Collect or clear the ₹10.00 balance before deleting')
    expect(page.locator('#sheet-deleteCustomer')).to_be_visible()
    expect(page.locator('#deleteCustomerConfirm')).to_be_enabled()
    assert not page.errors, page.errors
    page.close()


def test_add_customer_similar_name_asks_add_anyway(browser, server):
    page = open_app(browser, server)
    bodies = []
    def customers(route):
        body = json.loads(route.request.post_data)
        bodies.append(body)
        if body.get('confirm_similar'):
            route.fulfill(json={'id': 'c9', 'name': body['name'], 'balance': 0, 'credit_limit': 0})
        else:
            route.fulfill(status=409, json={'detail': 'Similar customer exists', 'similar': ['Asha', 'Aasha K']})
    page.route('**/api/customers', customers)
    page.locator('[data-nav=credit]').click()
    page.locator('#page-credit [data-sheet=customer]').click()
    page.locator('#customer [name=name]').fill('Aasha')
    page.locator('#customer button.primary').click()
    prompt = page.locator('#similarPrompt')
    expect(prompt).to_be_visible()
    expect(prompt).to_contain_text('Similar: Asha, Aasha K. Add anyway?')
    expect(page.locator('#sheet-customer')).to_be_visible()
    assert bodies == [{'name': 'Aasha', 'credit_limit': 0}]
    # Editing the name withdraws the question.
    page.locator('#customer [name=name]').fill('Aasha N')
    expect(prompt).to_be_hidden()
    page.locator('#customer button.primary').click()
    expect(prompt).to_be_visible()
    page.get_by_role('button', name='Add anyway').click()
    expect(page.locator('#sheet-customer')).to_be_hidden()
    assert bodies[1:] == [{'name': 'Aasha N', 'credit_limit': 0},
                          {'name': 'Aasha N', 'credit_limit': 0, 'confirm_similar': True}]
    expect(page.locator('#notice')).to_contain_text('Customer saved')
    # Reopening the form starts clean.
    page.locator('#page-credit [data-sheet=customer]').click()
    expect(prompt).to_be_hidden()
    expect(page.locator('#customer [name=name]')).to_have_value('')
    assert not page.errors, page.errors
    page.close()


def test_undo_sale_from_activity(browser, server):
    page = open_app(browser, server)
    held, bodies = [], []
    def void(route):
        bodies.append(json.loads(route.request.post_data))
        held.append(route)
    page.route('**/api/sales/s1/void', void)
    page.locator('[data-nav=activity]').click()
    undo = page.locator('#history').get_by_role('button', name=re.compile('Undo sale'))
    expect(undo).to_have_count(1)
    undo.click()
    sheet = page.locator('#sheet-undoSale')
    expect(sheet).to_be_visible()
    expect(sheet.get_by_role('heading', name='Undo this sale?')).to_be_visible()
    expect(sheet).to_contain_text('Bala')
    expect(sheet).to_contain_text('₹120.00')
    reason = page.get_by_label('Reason')
    expect(reason).to_be_focused()
    confirm = page.locator('#undoSaleConfirm')
    confirm.click()
    assert bodies == []
    reason.fill('Wrong customer')
    confirm.click()
    expect(confirm).to_be_disabled()
    assert len(bodies) == 1
    assert bodies[0]['reason'] == 'Wrong customer'
    assert UUID.match(bodies[0]['request_id']), bodies[0]
    before = len(page.state_requests)
    held.pop().fulfill(json={'sale_id': 's1', 'voided': True, 'credit_reversed': 12000,
                             'restored': [{'product_id': 'p1', 'name': 'Rice', 'quantity': 2000, 'unit': 'g'}]})
    expect(sheet).to_be_hidden()
    expect(page.locator('#notice')).to_contain_text('Sale undone')
    expect(page.locator('#notice')).to_contain_text('₹120.00')
    assert wait_until(page, lambda: len(page.state_requests) > before)

    # A failed void keeps the dialog open with the server's reason, and can be retried.
    page.unroute('**/api/sales/s1/void')
    page.route('**/api/sales/s1/void', lambda route: route.fulfill(
        status=409, json={'detail': 'This sale was already undone.'}))
    undo.click()
    expect(reason).to_have_value('')
    reason.fill('Duplicate')
    confirm.click()
    expect(page.locator('#undoSaleError')).to_have_text('This sale was already undone.')
    expect(confirm).to_be_enabled()
    expect(sheet).to_be_visible()
    assert not page.errors, page.errors
    page.close()


def test_undo_sale_from_customer_ledger_returns_to_customer(browser, server):
    page = open_app(browser, server)
    page.route('**/api/customers/c2/ledger', lambda route: route.fulfill(json=LEDGER))
    bodies = []
    def void(route):
        bodies.append(json.loads(route.request.post_data))
        route.fulfill(json={'sale_id': 's1', 'voided': True, 'credit_reversed': 12000, 'restored': []})
    page.route('**/api/sales/s1/void', void)
    page.locator('[data-nav=credit]').click()
    page.get_by_role('button', name=re.compile('^Open Bala')).click()
    page.locator('#customerLedger').get_by_role('button', name=re.compile('Undo sale')).click()
    expect(page.locator('#sheet-undoSale')).to_be_visible()
    expect(page.locator('#sheet-customerDetail')).to_be_hidden()
    page.get_by_role('button', name='Keep sale').click()
    expect(page.locator('#sheet-customerDetail')).to_be_visible()
    assert bodies == []
    page.locator('#customerLedger').get_by_role('button', name=re.compile('Undo sale')).click()
    page.get_by_label('Reason').fill('Entered twice')
    page.locator('#undoSaleConfirm').click()
    expect(page.locator('#sheet-customerDetail')).to_be_visible()
    expect(page.locator('#notice')).to_contain_text('Sale undone')
    assert bodies[0]['reason'] == 'Entered twice' and UUID.match(bodies[0]['request_id'])
    assert not page.errors, page.errors
    page.close()


def test_add_customer_limit_is_optional(browser, server):
    page = open_app(browser, server)
    bodies = []
    def customers(route):
        bodies.append(json.loads(route.request.post_data))
        route.fulfill(json={'id': 'c9', 'name': 'Esha', 'balance': 0, 'credit_limit': 0})
    page.route('**/api/customers', customers)
    page.locator('[data-nav=credit]').click()
    page.locator('#page-credit [data-sheet=customer]').click()
    page.locator('#customer [name=name]').fill('Esha')
    page.locator('#customer button.primary').click()
    expect(page.locator('#sheet-customer')).to_be_hidden()
    assert bodies == [{'name': 'Esha', 'credit_limit': 0}]
    page.close()


def test_header_sign_out_hidden_locally(browser, server):
    page = open_app(browser, server)
    expect(page.locator('#headerLogout')).to_be_hidden()
    expect(page.locator('#headerLogout')).to_have_attribute('aria-label', 'Sign out')
    page.close()


def test_header_sign_out_visible_when_auth_required(browser, server):
    page = open_app(browser, server, width=320, config={'authentication_required': True})
    button = page.locator('#headerLogout')
    expect(button).to_be_visible()
    for width in (320, 360, 430, 1024):
        page.set_viewport_size({'width': width, 'height': 800})
        for tab in ('home', 'credit', 'activity'):
            page.locator('[data-nav=' + tab + ']').click()
            assert no_overflow(page), (width, tab)
        box = button.bounding_box()
        assert box['x'] + box['width'] <= width and box['height'] >= 40, (width, box)
    if SHOTS:
        page.set_viewport_size({'width': 320, 'height': 740})
        page.screenshot(path=os.path.join(SHOTS, 'header-signout-320.png'))
    page.route('**/api/logout', lambda route: route.fulfill(json={}))
    with page.expect_request('**/api/logout') as request:
        button.click()
    assert request.value.method == 'POST'
    page.close()


def test_activity_marks_backend_voided_sale_and_formats_undo_entry(browser, server):
    # Shapes captured from the real backend on 2026-12-06: void_sale() adds voided_at/void_reason/voided_by
    # at the top level of the sale record and records a movement of kind 'void' whose amount is paise.
    voided = {**SALE, 'voided_at': '2026-12-06T03:40:00+00:00', 'void_reason': 'wrong item', 'voided_by': 'local'}
    page = open_app(browser, server, sales=(voided,))
    page.snapshot['movements'] = [{'kind': 'void', 'entity_id': 'c2', 'amount': 12000}]
    page.reload()
    page.locator('[data-nav=activity]').click()
    sale_row = page.locator('#history .history-sale')
    expect(sale_row).to_contain_text('Undone')
    expect(sale_row.locator('.undo-btn')).to_have_count(0)
    expect(page.locator('#history')).to_contain_text('Bala · Sale undone')
    expect(page.locator('#history')).to_contain_text('₹120.00')
    expect(page.locator('#history')).not_to_contain_text('+12000')
