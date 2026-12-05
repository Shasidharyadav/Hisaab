"""Browser regression test against actual API and a fresh disposable database."""
import os
import subprocess
import sys
import time
import urllib.request
import pytest
pytest.importorskip('playwright.sync_api')
from playwright.sync_api import sync_playwright, expect

@pytest.fixture
def server(tmp_path):
    import socket
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port=s.getsockname()[1]
    env=dict(os.environ, HISAAB_DB=str(tmp_path/'browser.sqlite3'))
    env.pop('GOOGLE_CLOUD_PROJECT',None)
    p=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    url=f'http://127.0.0.1:{port}'
    try:
        for _ in range(100):
            try:
                with urllib.request.urlopen(url+'/api/config',timeout=.2): break
            except OSError: time.sleep(.1)
        else: raise RuntimeError('Application failed to start')
        yield url
    finally:
        p.terminate()
        try:p.wait(timeout=10)
        except subprocess.TimeoutExpired:p.kill()

def test_mobile_business_flow(server,tmp_path):
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        context=browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,device_scale_factor=2)
        page=context.new_page()
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(server)
        expect(page.locator('#onboarding')).to_be_visible()
        expect(page.locator('#metrics')).to_contain_text('₹0')
        shortcut_arrows = page.locator('#page-home [data-prompt] .inline-arrow')
        expect(shortcut_arrows).to_have_count(3)
        expect(shortcut_arrows.first).to_be_visible()
        expect(shortcut_arrows.first).to_have_attribute('aria-hidden', 'true')
        page.locator('[data-nav=stock]').click()
        expect(page.locator('#page-stock')).to_be_visible()
        page.locator('#page-stock [data-sheet=product]').click()
        expect(page.locator('#sheet-product')).to_be_visible()
        product=page.locator('#product')
        product.locator('[name=name]').fill('QA rice')
        product.locator('[name=unit]').select_option('g')
        product.locator('[name=price]').fill('60')
        product.locator('[name=stock]').fill('5000')
        product.locator('[name=threshold]').fill('1000')
        product.locator('button.primary').click()
        expect(page.locator('#products')).to_contain_text('QA rice')
        page.locator('[data-stock-filter=low]').click()
        expect(page.locator('#products')).not_to_contain_text('QA rice')
        page.locator('[data-stock-filter=all]').click()
        expect(page.locator('#products')).to_contain_text('QA rice')
        stock_row = page.get_by_role('button', name='Receive stock for QA rice')
        expect(stock_row.locator('.inline-arrow')).to_be_visible()
        stock_row.click()
        expect(page.locator('#sheet-restock')).to_be_visible()
        expect(page.locator('#restockQuantity .quantity-unit')).to_have_text('g')
        expect(page.get_by_role('spinbutton', name='Quantity (g)')).to_be_visible()
        page.locator('#sheet-restock [data-close=restock]').click()
        page.locator('[data-nav=credit]').click()
        page.locator('#page-credit [data-sheet=customer]').click()
        customer=page.locator('#customer')
        customer.locator('[name=name]').fill('QA buyer')
        customer.locator('[name=limit]').fill('1000')
        customer.locator('button.primary').click()
        expect(page.locator('#customers')).to_contain_text('QA buyer')
        page.locator('[data-nav=voice]').click()
        page.locator('#page-voice [data-sheet=sale]').click()
        page.locator('#saleCustomer').select_option(label='QA buyer')
        sale_unit = page.locator('#items .quantity-unit').first
        expect(sale_unit).to_be_hidden()
        page.locator('#items select').first.select_option(label='QA rice')
        expect(sale_unit).to_have_text('g')
        page.locator('#items select').first.select_option('')
        expect(sale_unit).to_be_hidden()
        page.locator('#items select').first.select_option(label='QA rice')
        page.get_by_role('spinbutton', name='Quantity (g)').fill('2000')
        expect(page.locator('#saleEstimate')).to_contain_text('₹120')
        page.locator('#cash').fill('100')
        page.locator('#sale button.primary').click()
        expect(page.locator('#draft')).to_contain_text('₹120')
        expect(page.locator('#approve')).to_be_enabled()
        page.locator('#cancel').click()
        expect(page.locator('#sheet-review')).not_to_be_visible()
        page.locator('#page-voice [data-sheet=sale]').click()
        page.locator('#sale button.primary').click()
        expect(page.locator('#approve')).to_be_enabled()
        page.locator('#approve').click()
        expect(page.locator('#sheet-receipt')).to_be_visible()
        expect(page.locator('#receiptBody')).to_contain_text('₹120')
        expect(page.locator('#receiptBody')).to_contain_text('Reference:')
        out=os.environ.get('HISAAB_SCREENSHOTS')
        if out:
            from pathlib import Path
            Path(out).mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(Path(out)/'receipt.png'),animations='disabled')
        page.locator('#sheet-receipt button.primary').click()
        page.locator('[data-nav=credit]').click()
        expect(page.locator('#customers')).to_contain_text('₹20')
        expect(page.locator('#customers .inline-arrow')).to_be_visible()
        page.locator('#page-credit [data-sheet=repay]').click()
        page.locator('#repayCustomer').select_option(label='QA buyer')
        page.locator('#repay [name=amount]').fill('10')
        page.locator('#repay button.primary').click()
        expect(page.locator('#sheet-review')).to_be_visible()
        expect(page.locator('#draft')).to_contain_text('Review repayment')
        page.locator('#approve').click()
        expect(page.locator('#sheet-receipt')).to_be_visible()
        expect(page.locator('#receiptBody')).to_contain_text('Repayment received')
        page.locator('#sheet-receipt button.primary').click()
        page.locator('[data-nav=credit]').click()
        expect(page.locator('#customers')).to_contain_text('₹10')
        page.locator('[data-nav=stock]').click()
        expect(page.locator('#products')).to_contain_text('3000 g')
        page.locator('[data-nav=activity]').click()
        expect(page.locator('#history')).to_contain_text('QA buyer')
        page.locator('[data-nav=home]').click()
        expect(page.locator('#metrics')).to_contain_text('₹120')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
        page.reload()
        expect(page.locator('#metrics')).to_contain_text('₹120')
        assert page.request.get(server+'/manifest.webmanifest').ok
        assert page.request.get(server+'/assets/icon-192.png').ok
        page.evaluate('window.scrollTo(0,0)')
        page.locator('[data-prompt]').first.click()
        expect(page.locator('#instruction')).to_have_value('What stock is running low?')
        page.locator('[data-nav=home]').click()
        assert page.locator('.nav-item svg').count()==5
        assert 'undefined' not in page.locator('.bottom-nav').inner_text()
        assert not errors, errors
        # Only test fixtures in an isolated temporary database, never application seed data.
        out=os.environ.get('HISAAB_SCREENSHOTS')
        if out:
            from pathlib import Path
            Path(out).mkdir(parents=True,exist_ok=True)
            page.evaluate('window.scrollTo(0,0)')
            page.screenshot(path=str(Path(out)/'home.png'),animations='disabled')
            for tab in ['voice','stock','credit','activity']:
                page.locator('[data-nav='+tab+']').click()
                page.evaluate('window.scrollTo(0,0)')
                page.screenshot(path=str(Path(out)/(tab+'.png')),animations='disabled')
            page.locator('[data-nav=voice]').click()
            page.locator('#page-voice [data-sheet=sale]').click()
            page.locator('#items select').first.select_option(label='QA rice')
            page.get_by_role('spinbutton', name='Quantity (g)').fill('2000')
            page.screenshot(path=str(Path(out)/'new-sale.png'),animations='disabled')
            page.locator('#sheet-sale [data-close=sale]').click()
        for width,height in [(320,740),(430,932),(1024,900)]:
            page.set_viewport_size({'width':width,'height':height})
            for tab in ['home','stock','voice','credit','activity']:
                page.locator('[data-nav='+tab+']').click()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), (width,tab)
        page.set_viewport_size({'width':390,'height':844})
        for code,translated in [('te','కొత్త అమ్మకం'),('hi','नई बिक्री'),('ta','புதிய விற்பனை'),('kn','ಹೊಸ ಮಾರಾಟ'),('ml','പുതിയ വിൽപ്പന'),('mr','नवीन विक्री'),('bn','নতুন বিক্রি'),('gu','નવું વેચાણ'),('pa','ਨਵੀਂ ਵਿਕਰੀ')]:
            page.locator('#uiLanguage').select_option(code)
            page.locator('[data-nav=home]').click()
            expect(page.locator('#page-home')).to_contain_text(translated)
            expect(page.locator('#metrics')).to_contain_text('₹120')
            page.locator('[data-nav=stock]').click()
            expect(page.locator('#products')).to_contain_text('QA rice')
        page.locator('#uiLanguage').select_option('te')
        page.reload()
        expect(page.locator('#uiLanguage')).to_have_value('te')
        page.locator('[data-nav=home]').click()
        expect(page.locator('#page-home')).to_contain_text('కొత్త అమ్మకం')
        page.locator('#uiLanguage').select_option('en')
        assert not errors, errors
        browser.close()

def test_downloadable_language_pack(server):
    import json
    from pathlib import Path
    arb=json.loads((Path(__file__).resolve().parents[1]/'mobile/lib/l10n/app_en.arb').read_text(encoding='utf-8'))
    source=[v for k,v in arb.items() if not k.startswith('@')]
    pack={'version':'a'*64,'code':'fr','name':'French','machine_translated':True,'messages':{v:'FR '+v for v in source}}
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        page=browser.new_page(viewport={'width':390,'height':844})
        page.route('**/api/localization/languages',lambda route:route.fulfill(json={'version':'a'*64,'languages':[{'code':'fr','name':'French','machine_translated':True}]}))
        page.route('**/api/localization/packs/fr',lambda route:route.fulfill(json=pack))
        page.goto(server)
        expect(page.locator('#uiLanguage option[value=fr]')).to_have_count(1)
        page.locator('#uiLanguage').select_option('fr')
        expect(page.locator('#page-home')).to_contain_text('FR New sale')
        expect(page.locator('#translationWarning')).to_be_visible()
        page.unroute('**/api/localization/packs/fr')
        page.reload()
        expect(page.locator('#uiLanguage')).to_have_value('fr')
        expect(page.locator('#page-home')).to_contain_text('FR New sale')
        page.locator('#uiLanguage').select_option('en')
        expect(page.locator('#translationWarning')).not_to_be_visible()
        browser.close()


def test_read_only_shortcut_does_not_reload_dashboard(server):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(service_workers='block')
        page.goto(server)
        expect(page.locator('#metrics')).to_contain_text('₹0')
        read_paths = {'state', 'summary', 'telemetry', 'agent/workflows', 'agent/alerts', 'agent/briefing'}
        additional_reads = []
        page.on('request', lambda request: additional_reads.append(request.url)
                if request.url.removeprefix(server + '/api/') in read_paths else None)
        page.locator('[data-prompt]').first.click()
        page.locator('#command button').click()
        expect(page.locator('#reply')).to_have_text('No products are low on stock.')
        assert additional_reads == []


def test_receipt_survives_failed_post_commit_refresh(server):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(service_workers='block')
        headers = {'Origin': server}
        create = page.request.post(server + '/api/products', headers=headers, data={
            'name': 'QA item', 'unit': 'unit', 'price': 500, 'stock': 10, 'threshold': 0,
        })
        assert create.ok
        page.goto(server)
        expect(page.locator('#metrics')).to_contain_text('₹0')
        page.locator('[data-nav=voice]').click()
        page.locator('#page-voice [data-sheet=sale]').click()
        page.locator('#items select').first.select_option(label='QA item')
        page.locator('#items input').first.fill('1')
        page.locator('#sale button.primary').click()
        expect(page.locator('#approve')).to_be_enabled()
        page.route('**/api/state', lambda route: route.abort())
        page.locator('#approve').click()
        expect(page.locator('#receiptBody')).to_contain_text('₹5.00')
        expect(page.locator('#notice')).to_have_text('Transaction recorded. Refresh to see updated totals.')
        expect(page.locator('#approve')).to_be_disabled()
        assert page.request.get(server + '/api/summary').json()['sale_count'] == 1
