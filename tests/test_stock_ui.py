"""Stock page in the browser: display units, the owner's Edit product sheet and low-stock alerts."""
import re
import pytest
pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright, expect
from app.units import quantity_label

SKIP_SETUP = "localStorage.setItem('hisaab-setup-skipped:local-local','1')"


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


def add_product(page, server, **body):
    r = page.request.post(server + '/api/products', data=body, headers={'Origin': server})
    assert r.ok, r.text()
    return r.json()


def state(page, server):
    return {p['name']: p for p in page.request.get(server + '/api/state').json()['products']}


def open_page(browser, server, width=390):
    page = browser.new_page(viewport={'width': width, 'height': 800}, service_workers='block')
    page.add_init_script(SKIP_SETUP)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.errors = errors
    return page


def product_item(page, name):
    return page.locator('#products .product-item').filter(has=page.locator('.product-name', has_text=name))


def test_js_unit_labels_match_the_server(browser, server):
    page = browser.new_page()
    page.goto(server + '/healthz')
    cases = [[1500, 'g', None], [1, 'unit', None], [20, 'unit', 'packet'], [1, 'unit', 'packet'], [3, 'unit', 'box'],
             [1, 'unit', 'box'], [1500, 'g', 'g'], [500, 'g', 'kg'], [2000, 'ml', 'l'], [250, 'ml', 'ml'],
             [12500, 'ml', None], [1234, 'g', 'kg'], [0, 'unit', 'pcs'], [5, 'unit', 'kg'], [7, 'g', 'packet']]
    got = page.evaluate("""async (cases) => {
      const s = await import('/assets/stock.js');
      const attempt = f => { try { return f(); } catch (e) { return 'ERROR'; } };
      const form = o => ({get: k => o[k] ?? null});
      return {
        labels: cases.map(([q, base, display]) => s.quantityLabel(q, base, display ?? undefined)),
        base: [attempt(() => s.toBase('1.5', 'kg', 'Stock')), attempt(() => s.toBase('0.25', 'l', 'Stock')),
               attempt(() => s.toBase('250', 'g', 'Stock')), attempt(() => s.toBase('2.5', 'packet', 'Stock')),
               attempt(() => s.toBase('1.2345', 'kg', 'Stock')), attempt(() => s.toBase('', 'kg', 'Alert', true)),
               attempt(() => s.toBase('-1', 'kg', 'Stock'))],
        payload: [
          s.productPayload(form({name: ' Toothpaste ', unit: 'packet', pack_size: ' 100 g ', price: '55',
                                 stock: '20', threshold: '5'})),
          s.productPayload(form({name: 'Rice', unit: 'kg', price: '60.5', stock: '1.5', threshold: '0.5'})),
          attempt(() => s.productPayload(form({name: 'Bad', unit: 'kg', price: '0', stock: '1', threshold: ''}))),
        ],
        suffix: ['kg', 'g', 'l', 'ml', 'pcs', 'packet', 'box'].map(s.priceSuffix),
      };
    }""", cases)
    assert got['labels'] == [quantity_label(q, base, display) for q, base, display in cases]
    assert got['base'] == [1500, 250, 250, 'ERROR', 'ERROR', 0, 'ERROR']
    assert got['payload'] == [
        {'name': 'Toothpaste', 'unit': 'unit', 'display_unit': 'packet', 'pack_size': '100 g', 'price': 5500,
         'stock': 20, 'threshold': 5},
        {'name': 'Rice', 'unit': 'g', 'display_unit': 'kg', 'pack_size': '', 'price': 6050, 'stock': 1500,
         'threshold': 500},
        'ERROR']
    assert got['suffix'] == ['per kg', 'per kg', 'per litre', 'per litre', 'per piece', 'per packet', 'per box']
    page.close()


def test_add_packet_and_kg_products_from_the_sheet(browser, server):
    page = open_page(browser, server)
    page.goto(server)
    page.locator('[data-nav=stock]').click()
    sheet = page.locator('#product')
    page.locator('#page-stock [data-sheet=product]').click()
    expect(sheet.locator('[name=unit] option')).to_have_text(
        ['Kilogram (kg)', 'Gram (g)', 'Litre (L)', 'Millilitre (ml)', 'Piece (pcs)', 'Packet', 'Box'])
    sheet.locator('[name=name]').fill('Toothpaste')
    sheet.locator('[name=unit]').select_option('packet')
    expect(page.locator('#productPriceLabel')).to_have_text('Price ₹ per packet')
    sheet.locator('[name=pack_size]').fill('100 g')
    sheet.locator('[name=price]').fill('55')
    sheet.locator('[name=stock]').fill('20')
    sheet.locator('[name=threshold]').fill('5')
    sheet.locator('button.primary').click()
    paste = product_item(page, 'Toothpaste')
    expect(paste).to_contain_text('Toothpaste · 100 g')
    expect(paste.locator('.product-stock')).to_have_text('20 packets')
    expect(paste).to_contain_text('₹55.00 per packet')
    expect(paste).to_contain_text('Alert at 5 packets')
    expect(paste.locator('.badge-low')).to_have_count(0)

    page.locator('#page-stock [data-sheet=product]').click()
    sheet.locator('[name=name]').fill('Rice')
    sheet.locator('[name=unit]').select_option('kg')
    expect(page.locator('#productPriceLabel')).to_have_text('Price ₹ per kg')
    sheet.locator('[name=price]').fill('60')
    sheet.locator('[name=stock]').fill('1.5')
    sheet.locator('[name=threshold]').fill('2')
    sheet.locator('button.primary').click()
    rice = product_item(page, 'Rice')
    expect(rice.locator('.product-stock')).to_have_text('1.5 kg')
    expect(rice.locator('.badge-low')).to_have_text('Low')
    products = state(page, server)
    assert {k: products['Toothpaste'][k] for k in ('unit', 'display_unit', 'pack_size', 'price', 'stock', 'threshold')} \
        == {'unit': 'unit', 'display_unit': 'packet', 'pack_size': '100 g', 'price': 5500, 'stock': 20, 'threshold': 5}
    assert {k: products['Rice'][k] for k in ('unit', 'display_unit', 'stock', 'threshold')} \
        == {'unit': 'g', 'display_unit': 'kg', 'stock': 1500, 'threshold': 2000}
    expect(page.locator('#lowStock')).to_contain_text('1.5 kg')
    # Receive stock for a packet product names the unit being counted.
    page.get_by_role('button', name='Receive stock for Toothpaste').click()
    expect(page.locator('#restockQuantity .quantity-unit')).to_have_text('Packet')
    assert page.errors == []
    page.close()


def test_edit_threshold_moves_product_in_and_out_of_low_stock(browser, server):
    page = open_page(browser, server, width=320)
    page.goto(server + '/healthz')
    add_product(page, server, name='Dal', unit='g', price=9000, stock=3000, threshold=1000)
    page.goto(server)
    stock_badge = page.locator('button[data-nav=stock] .nav-badge')
    expect(stock_badge).to_be_hidden()
    expect(page.locator('#homeLowStock')).to_be_hidden()
    page.locator('[data-nav=stock]').click()
    dal = product_item(page, 'Dal')
    expect(dal.locator('.product-stock')).to_have_text('3 kg')
    expect(dal.locator('.badge-low')).to_have_count(0)
    dal.get_by_role('button', name='Edit Dal').click()
    edit = page.locator('#editProduct')
    expect(page.locator('#sheet-editProduct')).to_be_visible()
    expect(edit.locator('[name=threshold]')).to_have_value('1')
    expect(edit.locator('[name=display_unit] option')).to_have_text(['Kilogram (kg)', 'Gram (g)'])
    expect(page.locator('#editProductStock')).to_contain_text('3 kg')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
    edit.locator('[name=threshold]').fill('3.5')
    edit.locator('[name=pack_size]').fill('1 kg pack')
    edit.locator('button[type=submit]').click()
    expect(page.locator('#sheet-editProduct')).to_be_hidden()
    expect(dal.locator('.badge-low')).to_have_text('Low')
    expect(dal).to_contain_text('Dal · 1 kg pack')
    expect(dal).to_contain_text('Alert at 3.5 kg')
    expect(stock_badge).to_have_text('1')
    assert state(page, server)['Dal']['threshold'] == 3500
    page.locator('[data-nav=home]').click()
    expect(page.locator('#homeLowStock')).to_be_visible()
    expect(page.locator('#homeLowStockList')).to_contain_text('Dal · 1 kg pack')
    expect(page.locator('#homeLowStockList')).to_contain_text('3 kg · alert at 3.5 kg')
    page.locator('#homeLowStockLink').click()
    expect(page.locator('#page-stock')).to_be_visible()
    expect(page.locator('[data-stock-filter=low]')).to_have_attribute('aria-pressed', 'true')
    # Switching to grams keeps the same alert level, written in grams.
    dal.get_by_role('button', name='Edit Dal').click()
    edit.locator('[name=display_unit]').select_option('g')
    expect(edit.locator('[name=threshold]')).to_have_value('3500')
    edit.locator('[name=threshold]').fill('2000')
    edit.locator('button[type=submit]').click()
    expect(page.locator('#sheet-editProduct')).to_be_hidden()
    page.locator('[data-stock-filter=all]').click()
    expect(dal.locator('.product-stock')).to_have_text('3000 g')
    expect(dal.locator('.badge-low')).to_have_count(0)
    expect(stock_badge).to_be_hidden()
    assert state(page, server)['Dal']['display_unit'] == 'g'
    assert page.errors == []
    page.close()


def test_edit_errors_stay_in_the_sheet(browser, server):
    page = open_page(browser, server)
    page.goto(server + '/healthz')
    add_product(page, server, name='Soap', unit='unit', price=2500, stock=20, threshold=2)
    add_product(page, server, name='Oil', unit='ml', price=15000, stock=2000, threshold=500)
    page.goto(server)
    page.locator('[data-nav=stock]').click()
    product_item(page, 'Soap').get_by_role('button', name='Edit Soap').click()
    edit = page.locator('#editProduct')
    expect(edit.locator('[name=display_unit] option')).to_have_text(['Piece (pcs)', 'Packet', 'Box'])
    edit.locator('[name=threshold]').fill('2.5')
    edit.locator('button[type=submit]').click()
    expect(page.locator('#editProductError')).to_contain_text('whole number')
    edit.locator('[name=threshold]').fill('3')
    edit.locator('[name=name]').fill('oil')
    edit.locator('button[type=submit]').click()
    expect(page.locator('#editProductError')).to_contain_text('already exists')
    expect(page.locator('#sheet-editProduct')).to_be_visible()
    assert state(page, server)['Soap']['threshold'] == 2
    page.close()


@pytest.mark.parametrize('role,owner', [('operator', False), ('owner', True)])
def test_only_the_owner_sees_edit(browser, server, role, owner):
    page = open_page(browser, server)
    page.route('**/api/session', lambda route: route.fulfill(
        json={'authenticated': True, 'shop_id': 'local', 'uid': 'local', 'role': role}))
    page.goto(server + '/healthz')
    add_product(page, server, name='Soap', unit='unit', price=2500, stock=20, threshold=2)
    page.goto(server)
    page.locator('[data-nav=stock]').click()
    expect(page.locator('#products')).to_contain_text('Soap')
    expect(page.locator('#products .product-edit')).to_have_count(1 if owner else 0)
    page.close()


def sell(page, items):
    page.locator('[data-nav=voice]').click()
    page.locator('#page-voice [data-sheet=sale]').click()
    rows = page.locator('#items .item')
    for index, (label, quantity) in enumerate(items):
        if index:
            page.locator('#addItem').click()
        rows.nth(index).locator('select').select_option(label=label)
        rows.nth(index).locator('input').fill(str(quantity))
    page.locator('#sale button.primary').click()


def test_low_stock_toast_and_badge_after_a_sale(browser, server):
    page = open_page(browser, server)
    page.goto(server + '/healthz')
    add_product(page, server, name='Rice', unit='g', price=6000, stock=5000, threshold=2000)
    add_product(page, server, name='Toothpaste', unit='unit', price=5500, stock=6, threshold=5,
                display_unit='packet', pack_size='100 g')
    add_product(page, server, name='Soap', unit='unit', price=2500, stock=50, threshold=2)
    page.goto(server)
    expect(page.locator('button[data-nav=stock] .nav-badge')).to_be_hidden()
    sell(page, [('Rice', 3000), ('Toothpaste', 2), ('Soap', 1)])
    draft = page.locator('#draft')
    expect(draft).to_contain_text('Rice · 3 kg')
    expect(draft).to_contain_text('Toothpaste · 2 packets')
    expect(draft).to_contain_text('Soap · 1 pc')
    page.locator('#approve').click()
    expect(page.locator('#sheet-receipt')).to_be_visible()
    expect(page.locator('#receiptBody')).to_contain_text('Toothpaste · 2 packets')
    toasts = page.locator('#stockToasts .stock-toast')
    expect(toasts).to_have_count(2)   # Soap is far above its alert: no toast
    rice_toast = toasts.filter(has_text='Rice')
    expect(rice_toast).to_have_text('Rice: 2 kg left — alert at 2 kg')
    expect(toasts.filter(has_text='Toothpaste')).to_have_text('Toothpaste · 100 g: 4 packets left — alert at 5 packets')
    expect(rice_toast).to_be_visible()
    badge = page.locator('button[data-nav=stock] .nav-badge')
    expect(badge).to_have_text('2')
    expect(page.locator('button[data-nav=stock]')).to_have_attribute('aria-label', 'Stock, 2 low')
    rice_toast.click()   # clickable above the receipt sheet; a tap dismisses it
    expect(toasts).to_have_count(1)
    page.locator('#sheet-receipt button.primary').click()
    expect(toasts).to_have_count(1)    # still shown after the receipt closes
    expect(toasts.first).to_be_visible()
    page.locator('[data-nav=home]').click()
    expect(page.locator('#homeLowStockList .row')).to_have_count(2)
    expect(page.locator('#homeLowStockList')).to_contain_text('4 packets · alert at 5 packets')
    page.locator('[data-nav=activity]').click()
    expect(page.locator('#events')).to_contain_text('Toothpaste · remaining 4 packets')
    assert page.errors == []
    page.close()


def test_setup_rows_offer_the_same_units(browser, server):
    page = open_page(browser, server)
    page.add_init_script("localStorage.removeItem('hisaab-setup-skipped:local-local')")
    page.goto(server)
    expect(page.locator('#page-setup')).to_be_visible()
    row = page.locator('#setupRows .setup-row').first
    expect(row.locator('[name=unit] option')).to_have_text(
        ['Kilogram (kg)', 'Gram (g)', 'Litre (L)', 'Millilitre (ml)', 'Piece (pcs)', 'Packet', 'Box'])
    row.locator('[name=name]').fill('Biscuits')
    row.locator('[name=unit]').select_option('packet')
    expect(row.locator('[name=price]')).to_have_attribute('placeholder', 'per packet')
    row.locator('[name=pack_size]').fill('75 g')
    row.locator('[name=price]').fill('10')
    row.locator('[name=stock]').fill('48')
    row.locator('[name=threshold]').fill('12')
    page.locator('#setupSubmit').click()
    expect(page.locator('#page-home')).to_be_visible()
    biscuits = state(page, server)['Biscuits']
    assert {k: biscuits[k] for k in ('unit', 'display_unit', 'pack_size', 'price', 'stock', 'threshold')} == \
        {'unit': 'unit', 'display_unit': 'packet', 'pack_size': '75 g', 'price': 1000, 'stock': 48, 'threshold': 12}
    page.locator('[data-nav=stock]').click()
    expect(product_item(page, 'Biscuits').locator('.product-stock')).to_have_text('48 packets')
    page.close()
