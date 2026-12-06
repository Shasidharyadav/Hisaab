"""Admin sign-in toggle and panel. Production API responses are simulated with
Playwright routes; the server itself runs in local mode (no auth, admin 404)."""
import json
import re
import pytest
pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright, expect


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


OVERVIEW = {
    'shops': [
        {'shop_id': 's1', 'name': 'Ravi Stores', 'created': '2026-12-01T00:00:00+00:00',
         'members': [{'uid': 'u1', 'email': 'ravi@example.com', 'role': 'owner', 'active': True, 'disabled': False}],
         'products': 12, 'customers': 4, 'sales_total': 123450},
        {'shop_id': 's2', 'name': 'Lakshmi Kirana with a very long shop name that must wrap on small phones', 'created': None,
         'members': [{'uid': 'u2', 'email': 'a-very-long-owner-address-for-wrapping@example-domain.co.in', 'role': 'owner',
                      'active': False, 'disabled': True}],
         'products': 0, 'customers': 0, 'sales_total': 0},
    ],
    'totals': {'shops': 2, 'users': 2, 'sales_total': 123450},
}


def wait_until(page, condition, timeout_ms=5000):
    for _ in range(timeout_ms // 50):
        if condition():
            return
        page.wait_for_timeout(50)
    assert condition()


def production(page, calls, admin_session=False):
    def fulfil(status, body):
        return lambda route: route.fulfill(status=status, content_type='application/json', body=json.dumps(body))

    def record(name, status, body):
        def handler(route):
            req = route.request
            calls.append((name, req.post_data_json if req.method == 'POST' else None))
            route.fulfill(status=status, content_type='application/json', body=json.dumps(body))
        return handler

    page.route('**/api/config', fulfil(200, {'cloud_configured': False, 'local_only': False,
                                             'authentication_required': True, 'capabilities': {}}))
    page.route('**/api/session', fulfil(401, {'detail': 'Sign in required'}))
    page.route('**/api/login', record('shop-login', 401, {'detail': 'Sign-in failed'}))
    page.route('**/api/admin/session', fulfil(200, {'email': 'boss@example.com'}) if admin_session
               else fulfil(401, {'detail': 'Admin sign-in required'}))
    page.route('**/api/admin/login', record('login', 200, {'email': 'boss@example.com'}))
    page.route('**/api/admin/overview', record('overview', 200, OVERVIEW))
    page.route('**/api/admin/users/*/disable', record('disable', 200, {**OVERVIEW['shops'][0]['members'][0], 'active': False, 'disabled': True}))
    page.route('**/api/admin/users/u1/password', record('password', 200, OVERVIEW['shops'][0]['members'][0]))
    page.route('**/api/admin/users/u2/password', record('password', 403, {'detail': "Platform admin passwords can't be reset here."}))
    page.route('**/api/admin/shops', record('create', 200, {
        'shop_id': 's3', 'name': 'New Mart', 'created': '2026-12-06T00:00:00+00:00', 'account_created': True,
        'members': [{'uid': 'u3', 'email': 'new@example.com', 'role': 'owner', 'active': True, 'disabled': False}],
        'products': 0, 'customers': 0, 'sales_total': 0}))
    page.route('**/api/admin/logout', record('logout', 200, {'authenticated': False}))


def test_admin_toggle_hidden_in_local_mode(browser, server):
    page = browser.new_page()
    page.goto(server)
    expect(page.locator('#main')).to_be_visible()
    expect(page.locator('#authMode')).to_have_count(1)
    expect(page.locator('#authMode')).to_be_hidden()
    expect(page.locator('#reviewerAccess')).to_be_hidden()
    expect(page.locator('#page-admin')).to_have_count(1)
    expect(page.locator('#page-admin')).to_be_hidden()
    assert page.request.get(server + '/api/admin/session').status == 404


def test_reviewer_notice_on_sign_in(browser, server):
    page = browser.new_page(viewport={'width': 320, 'height': 740})
    calls = []
    production(page, calls)
    page.goto(server)
    notice = page.locator('#reviewerAccess')
    expect(notice).to_be_visible()
    expect(notice).to_contain_text('slide 15')
    expect(notice).to_contain_text('Shop login')
    expect(notice).to_contain_text('Admin access instructions')
    expect(notice).to_contain_text('AI usage and session limits')
    page.click('[data-auth-mode=admin]')
    expect(notice).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert not calls
    page.close()


def test_shop_mode_is_default_and_posts_shop_login(browser, server):
    page = browser.new_page()
    calls = []
    production(page, calls)
    page.goto(server)
    expect(page.locator('#authMode')).to_be_visible()
    expect(page.locator('[data-auth-mode=shop]')).to_have_attribute('aria-pressed', 'true')
    page.fill('#loginForm [name=email]', 'owner@example.com')
    page.fill('#loginForm [name=password]', 'owner-pass')
    page.click('#loginForm button')
    expect(page.locator('#authError')).to_have_text('Sign-in failed')
    assert [c[0] for c in calls] == ['shop-login']


def test_admin_login_panel_search_disable_create_and_sign_out(browser, server):
    page = browser.new_page(viewport={'width': 320, 'height': 740})
    calls = []
    production(page, calls)
    page.goto(server)
    page.click('[data-auth-mode=admin]')
    expect(page.locator('[data-auth-mode=admin]')).to_have_attribute('aria-pressed', 'true')
    page.fill('#loginForm [name=email]', 'boss@example.com')
    page.fill('#loginForm [name=password]', 'admin-pass-1')
    page.click('#loginForm button')
    panel = page.locator('#page-admin')
    expect(panel).to_be_visible()
    assert calls[0] == ('login', {'email': 'boss@example.com', 'password': 'admin-pass-1'})
    for hidden in ('#authGate', '#main', '.bottom-nav', '.app-header'):
        expect(page.locator(hidden)).to_be_hidden()
    expect(page.locator('#adminShopCount')).to_have_text('2')
    expect(page.locator('#adminUserCount')).to_have_text('2')
    expect(page.locator('#adminSalesTotal')).to_have_text('₹1,234.50')
    expect(page.locator('#adminShops > li')).to_have_count(2)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')

    page.fill('#adminSearch', 'RAVI@')
    expect(page.locator('#adminShops > li')).to_have_count(1)
    expect(page.locator('#adminShops > li h3')).to_have_text('Ravi Stores')
    page.fill('#adminSearch', '')
    expect(page.locator('#adminShops > li')).to_have_count(2)
    expect(page.get_by_role('button', name='Enable a-very-long-owner-address-for-wrapping@example-domain.co.in')).to_be_visible()

    # Declining the confirmation sends nothing; accepting disables.
    page.once('dialog', lambda d: d.dismiss())
    page.get_by_role('button', name='Disable ravi@example.com').click()
    page.wait_for_timeout(200)
    assert 'disable' not in [c[0] for c in calls]
    page.once('dialog', lambda d: d.accept())
    page.get_by_role('button', name='Disable ravi@example.com').click()
    wait_until(page, lambda: [c[0] for c in calls].count('overview') == 2)
    assert ('disable', {}) in calls

    pw = page.locator('#adminOwnerPassword')
    page.fill('#adminShopName', 'New Mart')
    page.fill('#adminOwnerEmail', 'new@example.com')
    pw.fill('temp-pass-9')
    expect(pw).to_have_attribute('type', 'password')
    page.click('#adminPasswordToggle')
    expect(pw).to_have_attribute('type', 'text')
    expect(page.locator('#adminPasswordToggle')).to_have_attribute('aria-pressed', 'true')
    page.click('#adminCreateForm button[type=submit]')
    expect(page.locator('#adminCreateResult')).to_contain_text('New Mart')
    assert ('create', {'shop_name': 'New Mart', 'owner_email': 'new@example.com', 'owner_password': 'temp-pass-9'}) in calls
    expect(pw).to_have_value('')
    expect(pw).to_have_attribute('type', 'password')
    wait_until(page, lambda: [c[0] for c in calls].count('overview') == 3)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')

    page.click('#adminSignOut')
    wait_until(page, lambda: 'logout' in [c[0] for c in calls])


def test_admin_resets_a_user_password(browser, server):
    page = browser.new_page(viewport={'width': 320, 'height': 740})
    calls = []
    production(page, calls, admin_session=True)
    page.goto(server)
    expect(page.locator('#page-admin')).to_be_visible()
    dialog = page.locator('#adminResetDialog')
    expect(dialog).to_be_hidden()
    page.get_by_role('button', name='Reset password for ravi@example.com').click()
    expect(dialog).to_be_visible()
    expect(dialog).to_contain_text('ravi@example.com')
    field = page.locator('#adminResetPassword')
    expect(field).to_be_focused()
    expect(field).to_have_attribute('type', 'password')
    page.click('#adminResetToggle')
    expect(field).to_have_attribute('type', 'text')
    expect(page.locator('#adminResetToggle')).to_have_attribute('aria-pressed', 'true')
    # Too short: the browser blocks the submit, nothing is sent.
    field.fill('short')
    page.click('#adminResetForm button[type=submit]')
    page.wait_for_timeout(200)
    assert 'password' not in [c[0] for c in calls]
    field.fill('new-pass-123')
    page.click('#adminResetForm button[type=submit]')
    expect(page.locator('#adminResetResult')).to_contain_text('ravi@example.com')
    expect(page.locator('#adminResetResult')).to_contain_text('signed out')
    assert ('password', {'password': 'new-pass-123'}) in calls
    expect(field).to_have_value('')
    expect(field).to_have_attribute('type', 'password')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
    page.click('#adminResetCancel')
    expect(dialog).to_be_hidden()

    # A refusal from the server is shown in the dialog, which stays open.
    page.get_by_role('button', name='Reset password for a-very-long-owner-address-for-wrapping@example-domain.co.in').click()
    expect(field).to_have_value('')
    expect(page.locator('#adminResetResult')).to_have_text('')
    field.fill('another-pass-1')
    page.click('#adminResetForm button[type=submit]')
    expect(page.locator('#adminResetResult')).to_have_text("Platform admin passwords can't be reset here.")
    expect(page.locator('#adminResetResult')).to_have_class(re.compile('error'))
    expect(dialog).to_be_visible()
    page.keyboard.press('Escape')
    expect(dialog).to_be_hidden()


def test_existing_admin_session_opens_panel_directly(browser, server):
    page = browser.new_page()
    calls = []
    production(page, calls, admin_session=True)
    page.goto(server)
    expect(page.locator('#page-admin')).to_be_visible()
    expect(page.locator('#adminWho')).to_contain_text('boss@example.com')
    expect(page.locator('#authGate')).to_be_hidden()
    assert 'shop-login' not in [c[0] for c in calls]
