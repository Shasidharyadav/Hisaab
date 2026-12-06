"""Phone Back button: tabs are history entries, Back closes an open sheet first, and on Home the
first Back asks "Press back again to exit" instead of closing the app."""
import re
import pytest
pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright, expect

SKIP_SETUP = "localStorage.setItem('hisaab-setup-skipped:local-local','1')"


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


def open_app(browser, server, path='', skip_setup=True):
    page = browser.new_page(viewport={'width': 390, 'height': 844}, service_workers='block')
    if skip_setup:
        page.add_init_script(SKIP_SETUP)
    page.errors = []
    page.on('pageerror', lambda e: page.errors.append(str(e)))
    page.goto(server + path)
    expect(page.locator('#metrics')).to_contain_text('₹0.00')
    return page


def showing(page, name):
    expect(page.locator('#page-' + name)).to_be_visible()
    expect(page).to_have_url(re.compile('#' + name + '$'))


def test_tabs_are_history_entries(browser, server):
    page = open_app(browser, server)
    showing(page, 'home')
    page.locator('[data-nav=stock]').click()
    showing(page, 'stock')
    page.locator('[data-nav=credit]').click()
    showing(page, 'credit')
    expect(page.locator('[data-nav=credit]')).to_have_attribute('aria-current', 'page')
    page.go_back()
    showing(page, 'stock')
    expect(page.locator('[data-nav=stock]')).to_have_attribute('aria-current', 'page')
    page.go_back()
    showing(page, 'home')
    page.go_forward()
    showing(page, 'stock')
    # Tapping the tab you are already on adds no entry.
    page.locator('[data-nav=stock]').click()
    page.go_back()
    showing(page, 'home')
    assert not page.errors, page.errors
    page.close()


def test_back_closes_an_open_sheet_first(browser, server):
    page = open_app(browser, server)
    page.locator('[data-nav=credit]').click()
    page.locator('#page-credit [data-sheet=customer]').click()
    sheet = page.locator('#sheet-customer')
    expect(sheet).to_be_visible()
    page.go_back()
    expect(sheet).to_be_hidden()
    showing(page, 'credit')
    # A sheet opened on Home also closes without leaving the app.
    page.go_back()
    showing(page, 'home')
    page.locator('#page-home .quick[data-sheet=sale]').click()
    expect(page.locator('#sheet-sale')).to_be_visible()
    page.go_back()
    expect(page.locator('#sheet-sale')).to_be_hidden()
    showing(page, 'home')
    expect(page.locator('#notice')).not_to_contain_text('Press back again')
    assert not page.errors, page.errors
    page.close()


def test_home_needs_a_second_back_to_exit(browser, server):
    page = browser.new_page(viewport={'width': 390, 'height': 844}, service_workers='block')
    page.add_init_script(SKIP_SETUP)
    page.errors = []
    page.on('pageerror', lambda e: page.errors.append(str(e)))
    page.goto(server + '/healthz')  # the page the browser returns to when the app is left
    page.goto(server)
    expect(page.locator('#metrics')).to_contain_text('₹0.00')
    showing(page, 'home')
    # Chrome ignores history entries added before the first interaction, so the guard entry is
    # added on the first tap; a real user has touched the screen before pressing Back.
    page.locator('#page-home h1').first.click()
    page.go_back()
    expect(page.locator('#notice')).to_have_text('Press back again to exit')
    showing(page, 'home')
    # Too slow: the next Back asks again instead of leaving.
    page.wait_for_timeout(2300)
    page.go_back()
    showing(page, 'home')
    expect(page.locator('#notice')).to_have_text('Press back again to exit')
    page.go_back()
    expect(page).to_have_url(server + '/healthz')
    assert not page.errors, page.errors
    page.close()


def test_deep_links_and_typed_hashes_still_navigate(browser, server):
    page = open_app(browser, server, '#stock')
    showing(page, 'stock')
    page.evaluate("location.hash = '#credit'")
    showing(page, 'credit')
    page.go_back()
    showing(page, 'stock')
    # Back from a deep-linked page lands on Home rather than leaving the app.
    page.go_back()
    showing(page, 'home')
    page.go_back()
    expect(page.locator('#notice')).to_have_text('Press back again to exit')
    showing(page, 'home')
    page.evaluate("location.hash = '#nonsense'")
    showing(page, 'home')
    assert not page.errors, page.errors
    page.close()


def test_first_run_setup_redirect_then_back_goes_home(browser, server):
    page = browser.new_page(viewport={'width': 390, 'height': 844}, service_workers='block')
    page.goto(server)
    showing(page, 'setup')
    page.go_back()
    showing(page, 'home')
    page.close()
