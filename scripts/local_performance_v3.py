"""Measure real local HTTP payloads, catalogue scale and bounded admission profiles."""
import asyncio
from contextlib import closing
import json
from pathlib import Path
import tempfile
import time
from scripts.reliability_audit import seed, server, client, batch, percentile


async def profile(root):
    results=[]
    path=root/'http.sqlite3'
    store=seed(path)
    state=store.snapshot()
    totals=store.summary(include_low_stock=False)
    async with server(path) as (url,p,_):
        async with client(url,1) as c:
            first=await c.get('/api/state',headers={'Accept-Encoding':'identity','X-Hisaab-State-Version':'0'})
            assert first.status_code==200 and first.json()['changed']==state
            version=first.json()['version']
            for mode,headers in [('identity',{'Accept-Encoding':'identity'}),
                                 ('gzip',{'Accept-Encoding':'gzip'}),
                                 ('unchanged_delta',{'Accept-Encoding':'gzip','X-Hisaab-State-Version':version})]:
                samples=[]
                lengths=[]
                for _ in range(20):
                    start=time.perf_counter()
                    r=await c.get('/api/state',headers=headers)
                    samples.append((time.perf_counter()-start)*1000)
                    assert r.status_code==200
                    if mode=='unchanged_delta':
                        assert r.json()=={'version':version,'changed':{}}
                    else:
                        assert r.json()==state
                    lengths.append(int(r.headers['content-length']))
                row={'mode':mode,'p95_ms':percentile(samples),'wire_bytes':lengths[0],
                     'samples':len(samples),'passed':True}
                print('V3_PAYLOAD '+json.dumps(row),flush=True)
                results.append(row)
    for admission in (40,80,128):
        async with server(path,admission=admission) as (url,p,_):
            row=await batch(url,500,128,state,totals,allow_overload=True)
            recovery=await batch(url,5,5,state,totals)
            row.update(admission=admission,recovery_passed=recovery['passed'])
            assert row['passed'] and recovery['passed']
            print('V3_ADMISSION '+json.dumps(row),flush=True)
            results.append(row)
    for size in (1000,10000,100000):
        s=seed(root/f'catalogue-{size}.sqlite3',count=size)
        with closing(s.connect()) as conn:
            plan=[r['detail'] for r in conn.execute('EXPLAIN QUERY PLAN SELECT * FROM product WHERE name>? ORDER BY name LIMIT ?',('QA Product 000010',101))]
            assert any('SEARCH' in line and 'INDEX' in line for line in plan)
        page=s.catalogue_page('products',100)
        assert len(page['items'])==100
        samples=[]
        for _ in range(30):
            start=time.perf_counter()
            second=s.catalogue_page('products',100,page['next_cursor'])
            samples.append((time.perf_counter()-start)*1000)
            assert len(second['items'])==100 and second['items'][0]['name']=='QA Product 000101'
        row={'catalogue_size':size,'page_p95_ms':percentile(samples),'samples':len(samples),'query_plan':plan,'passed':True}
        print('V3_CATALOGUE '+json.dumps(row),flush=True)
        results.append(row)
    return results


async def main():
    with tempfile.TemporaryDirectory(prefix='hisaab-v3-') as directory:
        rows=await profile(Path(directory))
    output=Path('v3-results');output.mkdir(exist_ok=True)
    (output/'performance.json').write_text(json.dumps({'rows':rows,'passed':True},indent=2))


if __name__=='__main__':
    asyncio.run(main())
