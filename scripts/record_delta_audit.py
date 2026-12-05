"""Compare one catalogue mutation with old collection delta vs record delta, over real HTTP."""
import asyncio
import json
import os
os.environ['HISAAB_EXPERIMENTAL_RECORD_DELTAS']='1'
from pathlib import Path
import tempfile
import time
from scripts.reliability_audit import seed,server,client,percentile

async def main():
    results=[]
    with tempfile.TemporaryDirectory(prefix='record-delta-') as td:
        for size in (1000,10000,100000):
            path=Path(td)/f'{size}.sqlite3'
            s=seed(path,size)
            async with server(path) as (url,_,_):
                async with client(url,1) as c:
                    headers={'Accept-Encoding':'identity','X-Hisaab-State-Version':'0'}
                    first=await c.get('/api/state',headers=headers)
                    assert first.status_code==200
                    initial=first.json()
                    headers['X-Hisaab-State-Version']=initial['version']
                    s.movement('restock','00000000-0000-4000-8000-000000000001',1,'aaaaaaaa-0000-4000-8000-000000000001',True)
                    row={'records':size}
                    for name,extra in [('collection',{}),('record',{'X-Hisaab-State-Mode':'records'})]:
                        times=[]
                        for _ in range(10):
                            start=time.perf_counter()
                            r=await c.get('/api/state',headers={**headers,**extra})
                            times.append((time.perf_counter()-start)*1000)
                            assert r.status_code==200
                            data=r.json()
                            if name=='record':
                                assert data['patches']['products']['upserts'][0]['stock']==10001
                                assert len(data['patches']['products']['upserts'])==1
                            else:
                                assert len(data['changed']['products'])==size
                        row[name+'_bytes']=int(r.headers['content-length'])
                        row[name+'_p95_ms']=percentile(times)
                    assert row['record_bytes']<row['collection_bytes']
                    print('RECORD_DELTA '+json.dumps(row),flush=True)
                    results.append(row)
    out=Path('record-delta-results');out.mkdir(exist_ok=True)
    (out/'results.json').write_text(json.dumps(results,indent=2))
if __name__=='__main__':asyncio.run(main())
