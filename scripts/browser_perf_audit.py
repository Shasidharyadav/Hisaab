"""Local browser performance and reconnect smoke; synthetic data, no provider."""
import asyncio
import json
from pathlib import Path
import tempfile
import time

from playwright.async_api import async_playwright, expect
from scripts.reliability_audit import seed, server


async def main():
    with tempfile.TemporaryDirectory(prefix='hisaab-browser-') as directory:
        path=Path(directory)/'browser.sqlite3'
        store=seed(path,100)
        rows=[]
        async with server(path) as (url,p,cold):
            async with async_playwright() as pw:
                browser=await pw.chromium.launch()
                for profile in ('unthrottled','slow_mobile'):
                    context=await browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
                    page=await context.new_page()
                    errors=[]
                    page.on('pageerror',lambda error:errors.append(str(error)))
                    cdp=await context.new_cdp_session(page)
                    if profile=='slow_mobile':
                        await cdp.send('Network.enable')
                        await cdp.send('Network.emulateNetworkConditions',{'offline':False,'latency':150,
                                       'downloadThroughput':187500,'uploadThroughput':75000})
                        await cdp.send('Emulation.setCPUThrottlingRate',{'rate':4})
                    start=time.perf_counter()
                    await page.goto(url,wait_until='domcontentloaded',timeout=60000)
                    await expect(page.locator('#metrics')).to_contain_text('₹0',timeout=60000)
                    ready_ms=round((time.perf_counter()-start)*1000,2)
                    start=time.perf_counter()
                    await page.locator('[data-nav=stock]').click()
                    await expect(page.locator('#products')).to_contain_text('QA Product 000001',timeout=60000)
                    stock_ms=round((time.perf_counter()-start)*1000,2)
                    resources=await page.evaluate("performance.getEntriesByType('resource').map(x=>({duration:x.duration,transfer:x.transferSize}))")
                    await context.set_offline(True)
                    await expect(page.locator('#products')).to_contain_text('QA Product 000001')
                    assert not await page.evaluate('navigator.onLine')
                    await context.set_offline(False)
                    # Use the UI's documented refresh control after connectivity returns.
                    await page.locator('[data-nav=activity]').click()
                    async with page.expect_response(lambda r:'/api/state' in r.url and r.status==200,timeout=60000):
                        await page.locator('#refreshActivity').click()
                    await page.locator('[data-nav=stock]').click()
                    await expect(page.locator('#products')).to_contain_text('QA Product 000001',timeout=60000)
                    assert not errors,errors
                    row={'profile':profile,'load_to_metrics_ms':ready_ms,'stock_navigation_ms':stock_ms,
                         'resources':len(resources),'transfer_bytes':sum(r['transfer'] for r in resources),
                         'offline_visible':True,'reconnect_passed':True,'page_errors':len(errors)}
                    rows.append(row)
                    print('BROWSER '+json.dumps(row),flush=True)
                    await context.close()
                await browser.close()
        result={'rows':rows,'passed':True,'cold_start_ms':cold}
        Path('reliability-results').mkdir(exist_ok=True)
        Path('reliability-results/browser.json').write_text(json.dumps(result,indent=2))


if __name__=='__main__':
    asyncio.run(main())
