"""First-run stock setup: bulk entry, unit conversion, submit and skip."""
import time
import pytest
pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright, expect


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


def fill_row(page, index, name, unit, price, stock, threshold):
    row = page.locator('#setupRows .setup-row').nth(index)
    row.locator('[name=name]').fill(name)
    row.locator('[name=unit]').select_option(unit)
    row.locator('[name=price]').fill(price)
    row.locator('[name=stock]').fill(stock)
    row.locator('[name=threshold]').fill(threshold)


def products(page, server):
    return {p['name']: {k: p[k] for k in ('unit', 'price', 'stock', 'threshold')}
            for p in page.request.get(server + '/api/state').json()['products']}


def test_setup_row_conversions(browser, server):
    page = browser.new_page()
    page.goto(server + '/healthz')
    got = page.evaluate("""async () => {
      const {setupRow} = await import('/assets/setup.js');
      const attempt = (r) => { try { return setupRow(r); } catch (e) { return 'ERROR'; } };
      return [
        attempt({name: 'Rice', unit: 'kg', price: '60', stock: '50', threshold: '5'}),
        attempt({name: 'Milk', unit: 'litre', price: '56.5', stock: '12.25', threshold: '2'}),
        attempt({name: 'Soap', unit: 'piece', price: '40', stock: '50', threshold: ''}),
        attempt({name: '  ', unit: 'kg', price: '', stock: '', threshold: ''}),
        attempt({name: 'Soap', unit: 'piece', price: '40', stock: '2.5', threshold: '1'}),
        attempt({name: 'Dal', unit: 'kg', price: '', stock: '5', threshold: '1'}),
        attempt({name: 'Dal', unit: 'kg', price: '90', stock: '1.2345', threshold: '1'}),
        attempt({name: 'Dal', unit: 'kg', price: '-5', stock: '1', threshold: '1'}),
      ];
    }""")
    # Rows also send the display unit (old rows: kg / l / pcs) and an optional pack size.
    shown = lambda display: {'display_unit': display, 'pack_size': ''}
    assert got == [
        {'name': 'Rice', 'unit': 'g', 'price': 6000, 'stock': 50000, 'threshold': 5000, **shown('kg')},
        {'name': 'Milk', 'unit': 'ml', 'price': 5650, 'stock': 12250, 'threshold': 2000, **shown('l')},
        {'name': 'Soap', 'unit': 'unit', 'price': 4000, 'stock': 50, 'threshold': 0, **shown('pcs')},
        None, 'ERROR', 'ERROR', 'ERROR', 'ERROR',
    ]
    more = page.evaluate("""async () => {
      const {setupRow} = await import('/assets/setup.js');
      const attempt = (r) => { try { return setupRow(r); } catch (e) { return 'ERROR'; } };
      return [
        attempt({name: 'Paste', unit: 'packet', pack_size: ' 100 g ', price: '55', stock: '20', threshold: '5'}),
        attempt({name: 'Jeera', unit: 'g', price: '400', stock: '750', threshold: '100'}),
        attempt({name: 'Jeera', unit: 'g', price: '400', stock: '7.5', threshold: '1'}),
        attempt({name: 'Oil', unit: 'box', price: '1500', stock: '2', threshold: '', pack_size: 'x'.repeat(21)}),
      ];
    }""")
    assert more == [
        {'name': 'Paste', 'unit': 'unit', 'display_unit': 'packet', 'pack_size': '100 g', 'price': 5500, 'stock': 20,
         'threshold': 5},
        {'name': 'Jeera', 'unit': 'g', 'display_unit': 'g', 'pack_size': '', 'price': 40000, 'stock': 750,
         'threshold': 100},
        'ERROR', 'ERROR',
    ]


def test_new_shop_lands_on_setup_and_submits(browser, server):
    page = browser.new_page()
    page.goto(server)
    expect(page.locator('#page-setup')).to_be_visible()
    fill_row(page, 0, 'Rice', 'kg', '60', '50', '5')
    fill_row(page, 1, 'Soap', 'piece', '40', '50', '5')
    page.locator('#setupSubmit').click()
    expect(page.locator('#page-home')).to_be_visible()
    expect(page.locator('#notice')).to_contain_text('2 products added')
    assert products(page, server) == {
        'Rice': {'unit': 'g', 'price': 6000, 'stock': 50000, 'threshold': 5000},
        'Soap': {'unit': 'unit', 'price': 4000, 'stock': 50, 'threshold': 5},
    }
    page.locator('[data-nav=stock]').click()
    expect(page.locator('#products')).to_contain_text('Rice')


def test_add_row_button_adds_a_row(browser, server):
    page = browser.new_page()
    page.goto(server)
    rows = page.locator('#setupRows .setup-row')
    expect(rows).to_have_count(3)
    page.locator('#setupAddRow').click()
    expect(rows).to_have_count(4)


def test_skip_goes_home_and_is_remembered(browser, server):
    page = browser.new_page()
    page.goto(server)
    page.locator('#setupSkip').click()
    expect(page.locator('#page-home')).to_be_visible()
    page.reload()
    expect(page.locator('#page-home')).to_be_visible()
    expect(page.locator('#page-setup')).to_be_hidden()
    page.locator('#onboarding button').click()
    expect(page.locator('#page-setup')).to_be_visible()


def test_duplicate_row_stays_with_error(browser, server):
    page = browser.new_page()
    page.goto(server)
    fill_row(page, 0, 'Rice', 'kg', '60', '50', '5')
    fill_row(page, 1, 'Rice', 'kg', '62', '10', '1')
    page.locator('#setupSubmit').click()
    expect(page.locator('#setupRows .setup-row')).to_have_count(1)
    expect(page.locator('#setupRows .setup-row-error')).to_contain_text('already exists')
    expect(page.locator('#setupError')).to_contain_text('1 saved')
    expect(page.locator('#page-setup')).to_be_visible()
    assert list(products(page, server)) == ['Rice']


def test_submit_is_single_flight(browser, server):
    page = browser.new_page()
    def slow(route):
        time.sleep(0.4)
        route.continue_()
    page.route('**/api/products', slow)
    page.goto(server)
    fill_row(page, 0, 'Rice', 'kg', '60', '50', '5')
    page.locator('#setupSubmit').dblclick()
    expect(page.locator('#page-home')).to_be_visible()
    assert list(products(page, server)) == ['Rice']


def test_existing_shop_opens_home(browser, server):
    page = browser.new_page()
    page.request.post(server + '/api/products', data={'name': 'Rice', 'unit': 'g', 'price': 6000, 'stock': 1000, 'threshold': 10})
    page.goto(server)
    expect(page.locator('#page-home')).to_be_visible()
    expect(page.locator('#page-setup')).to_be_hidden()
