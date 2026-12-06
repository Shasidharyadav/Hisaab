"""Staff (operator role) do not see owner-only actions that the backend always refuses.

/api/session is mocked with page.route to report the role; local mode itself always reports 'owner'.
"""
import re
import pytest
pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright, expect

SKIP_SETUP = "localStorage.setItem('hisaab-setup-skipped:local-local','1')"
PRODUCTS = [{'id': 'p1', 'name': 'Rice', 'unit': 'g', 'price': 6000, 'stock': 5000, 'threshold': 1000, 'basis': 1000}]
CUSTOMERS = [{'id': 'c2', 'name': 'Bala', 'balance': 150000, 'credit_limit': 100000}]
SALE = {'transaction_id': 's1', 'status': 'committed', 'sale': {
    'customer_id': 'c2', 'customer': 'Bala', 'total': 12000, 'cash': 0, 'credit': 12000,
    'items': [{'product_id': 'p1', 'name': 'Rice', 'quantity': 2000, 'unit': 'g', 'amount': 12000}],
    'prior_balance': 138000, 'new_balance': 150000, 'credit_limit': 100000, 'issues': []}}
LEDGER = {'customer': CUSTOMERS[0], 'entries': [
    {'at': '2026-12-05T10:30:00+05:30', 'kind': 'sale', 'sale_id': 's1', 'total': 12000, 'cash': 0,
     'credit': 12000, 'summary': 'Rice 2 kg', 'voided': False}]}


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


def as_role(page, role):
    page.route('**/api/session', lambda route: route.fulfill(
        json={'authenticated': True, 'shop_id': 'local', 'uid': 'local', 'role': role}))


def open_shop(browser, server, role):
    """A shop with one product, customer and sale (state mocked) seen by the given role."""
    page = browser.new_page(service_workers='block')
    page.add_init_script(SKIP_SETUP)
    as_role(page, role)
    snapshot = {'products': PRODUCTS, 'customers': CUSTOMERS, 'sales': [SALE], 'events': [], 'movements': []}
    page.route('**/api/state', lambda route: route.fulfill(json=snapshot))
    page.route('**/api/customers/c2/ledger', lambda route: route.fulfill(json=LEDGER))
    page.goto(server)
    expect(page.locator('#page-home')).to_be_visible()
    return page


@pytest.mark.parametrize('role,owner', [('operator', False), ('owner', True)])
def test_empty_shop_setup_entry_points_follow_role(browser, server, role, owner):
    page = browser.new_page(service_workers='block')
    as_role(page, role)
    page.goto(server)
    if owner:
        expect(page.locator('#page-setup')).to_be_visible()
        page.locator('#setupSkip').click()
        expect(page.locator('#onboarding')).to_be_visible()
    else:
        expect(page.locator('#page-home')).to_be_visible()
        expect(page.locator('#metrics')).to_contain_text('₹0.00')
        expect(page.locator('#page-setup')).to_be_hidden()
        expect(page.locator('#onboarding')).to_be_hidden()
    page.locator('[data-nav=stock]').click()
    bulk = page.locator('#page-stock [data-go=setup]')
    expect(bulk).to_be_visible() if owner else expect(bulk).to_be_hidden()
    page.close()


@pytest.mark.parametrize('role,owner', [('operator', False), ('owner', True)])
def test_credit_owner_actions_follow_role(browser, server, role, owner):
    page = open_shop(browser, server, role)
    page.locator('[data-nav=activity]').click()
    expect(page.locator('#history .history-sale')).to_have_count(1)
    expect(page.locator('#history .undo-btn')).to_have_count(1 if owner else 0)
    page.locator('[data-nav=credit]').click()
    page.get_by_role('button', name=re.compile('^Open Bala')).click()
    expect(page.locator('#customerLedger .ledger-entry')).to_have_count(1)
    expect(page.locator('#customerLedger .undo-btn')).to_have_count(1 if owner else 0)
    for control in ('#editCustomer', '#deleteCustomer'):
        locator = page.locator(control)
        expect(locator).to_be_visible() if owner else expect(locator).to_be_hidden()
    expect(page.locator('#customerEditForm')).to_be_hidden()
    page.close()
