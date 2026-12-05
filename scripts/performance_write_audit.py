"""Exercise repeatable financial HTTP outcomes with a disposable SQLite ASGI gateway.

This test measures in-process gateway + SQLite, not transport, Firebase or cloud.
"""
import asyncio
from contextlib import closing
import json
import math
import os
from pathlib import Path
import tempfile
import time

import httpx


def percentile(values, q):
    return round(sorted(values)[math.ceil(len(values)*q)-1], 3) if values else None


async def main():
    for name in ('GOOGLE_API_KEY','GEMINI_API_KEY','GOOGLE_CLOUD_PROJECT','HISAAB_RUNTIME_RESOURCE','K_SERVICE'):
        os.environ.pop(name,None)
    os.environ['HISAAB_MODE']='local'
    with tempfile.TemporaryDirectory(prefix='hisaab-write-audit-') as tmp:
        os.environ['HISAAB_DB']=str(Path(tmp)/'isolated.sqlite3')
        os.environ['HISAAB_LOCAL_ORIGIN']='http://localhost:8080'
        from app import main as gateway
        store=gateway.local_store
        rows=[]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),base_url='http://localhost:8080',
                                     headers={'Origin':'http://localhost:8080'}) as client:
            async def post(path,payload):
                start=time.perf_counter()
                response=await client.post(path,json=payload)
                elapsed=(time.perf_counter()-start)*1000
                return response.status_code,response.json(),elapsed

            async def draft(product):
                code,data,ms=await post('/api/drafts',{'items':[{'product_id':product['id'],'quantity':1}]})
                assert code==200 and data['preview']['total']==199
                return data,ms

            async def confirm(d,approved=True,token=None):
                return await post('/api/drafts/'+d['draft_id']+'/commit',
                                  {'approved':approved,'confirmation_token':token or d['confirmation_token']})

            for workers in (1,5,10,25,50):
                products=[store.add_product(f'Independent {workers}-{i}','unit',199,1,0) for i in range(100)]
                gate=asyncio.Semaphore(workers)
                before=store.summary()['sale_count']
                async def one(product):
                    async with gate:
                        d,prepare_ms=await draft(product)
                        code,result,commit_ms=await confirm(d)
                        assert code==200 and result['transaction_id']==d['draft_id'] and result['sale']['total']==199
                        code,replayed,replay_ms=await confirm(d)
                        assert code==200 and replayed==result
                        return prepare_ms,commit_ms,replay_ms
                values=await asyncio.gather(*(one(p) for p in products))
                assert store.summary()['sale_count']==before+100
                assert all(store.read('products',p['id'])['stock']==0 for p in products)
                row={'workload':'independent_approved_sales','concurrency':workers,'unique_commits':100,'replays':100}
                for label,v in zip(('prepare','commit','replay'),zip(*values)):
                    row[label+'_p50_ms']=percentile(v,.5)
                    row[label+'_p95_ms']=percentile(v,.95)
                    row[label+'_p99_ms']=percentile(v,.99)
                rows.append(row);print('WRITE_AUDIT '+json.dumps(row),flush=True)

            for workers in (5,10,25,50):
                p=store.add_product(f'Contended {workers}','unit',199,1,0)
                before=store.summary()['sale_count']
                drafts=[(await draft(p))[0] for _ in range(workers)]
                bad=await confirm(drafts[0],False)
                assert bad[0]==409
                bad=await confirm(drafts[0],True,'wrong-token')
                assert bad[0]==409
                outcomes=await asyncio.gather(*(confirm(d) for d in drafts))
                wins=[(d,r) for d,r in zip(drafts,outcomes) if r[0]==200]
                assert len(wins)==1 and all(r[0] in (200,409) for r in outcomes)
                d,result=wins[0]
                repeated=await asyncio.gather(*(confirm(d) for _ in range(workers)))
                assert all(r[0]==200 and r[1]==result[1] for r in repeated)
                assert store.summary()['sale_count']==before+1 and store.read('products',p['id'])['stock']==0
                row={'workload':'competing_drafts','concurrency':workers,'unique_commits':1,'expected_conflicts':workers-1,
                     'valid_replays':workers,'rejected_unapproved_or_wrong_token':2}
                rows.append(row);print('WRITE_AUDIT '+json.dumps(row),flush=True)

            p=store.add_product('Cancelled test','unit',199,1,0)
            d,_=await draft(p)
            code,_,_=await post('/api/drafts/'+d['draft_id']+'/cancel',{'confirmation_token':d['confirmation_token']})
            assert code==200 and (await confirm(d))[0]==409 and store.read('products',p['id'])['stock']==1
            d,_=await draft(p)
            with closing(store.connect()) as conn,conn:
                conn.execute('UPDATE draft SET expires=0 WHERE id=?',(d['draft_id'],))
            assert (await confirm(d))[0]==409 and store.read('products',p['id'])['stock']==1
            assert store.summary()['sale_count']==504 and store.summary()['total_sales']==504*199
            Path('performance-results').mkdir(exist_ok=True)
            Path('performance-results/writes.json').write_text(json.dumps(rows,indent=2))
            print('WRITE_TOTAL '+json.dumps({'unique_commits':504,'all_invariants_passed':True,'cancelled_and_expired_rejected':True}),flush=True)


if __name__=='__main__':
    asyncio.run(main())
