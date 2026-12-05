"""Default rollout safety and coherent financial snapshot contract."""
from contextlib import closing
import uuid
from concurrent.futures import ThreadPoolExecutor
from app.core import Store
from app.local_sync import RECORDS


def test_default_has_no_record_journal_and_experiment_can_be_disabled(tmp_path,monkeypatch):
    monkeypatch.delenv('HISAAB_EXPERIMENTAL_RECORD_DELTAS',raising=False)
    path=tmp_path/'rollout.sqlite3'
    s=Store(path)
    p=s.add_product('Rice','unit',100,10,0)
    first=s.snapshot_records('0')
    s.movement('restock',p['id'],1,str(uuid.uuid4()),True)
    assert s.snapshot_records(first['version'])['changed']['products'][0]['stock']==11
    with closing(s.connect()) as c:
        assert c.execute("SELECT 1 FROM sqlite_master WHERE name=?",(RECORDS,)).fetchone() is None
    monkeypatch.setenv('HISAAB_EXPERIMENTAL_RECORD_DELTAS','1')
    exp=Store(path)
    initial=exp.snapshot_records('0')
    exp.movement('restock',p['id'],1,str(uuid.uuid4()),True)
    assert exp.snapshot_records(initial['version'])['patches']['products']['upserts'][0]['stock']==12
    monkeypatch.delenv('HISAAB_EXPERIMENTAL_RECORD_DELTAS')
    default=Store(path)
    assert default.snapshot_records(initial['version'])['changed']['products'][0]['stock']==12
    with closing(default.connect()) as c:
        assert not c.execute("SELECT name FROM sqlite_master WHERE type='trigger' AND name LIKE 'hisaab_record_v1_%'").fetchall()


def test_dashboard_records_and_totals_share_read_snapshot(tmp_path):
    s=Store(tmp_path/'dashboard.sqlite3')
    p=s.add_product('Rice','unit',199,100,0)
    buyer=s.add_customer('Buyer',100000)
    def write():
        for _ in range(20):
            d=s.prepare({'customer_id':buyer['id'],'cash_paise':0,'items':[{'product_id':p['id'],'quantity':1}]})
            s.commit(d['draft_id'],True,d['confirmation_token'])
    def read():
        for _ in range(50):
            data=s.dashboard('0')
            count=data['summary']['sale_count']
            assert len(data['changed']['sales'])==count
            assert data['summary']['total_sales']==count*199
            assert data['summary']['outstanding']==data['changed']['customers'][0]['balance']==count*199
            assert data['changed']['products'][0]['stock']==100-count
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[pool.submit(write),pool.submit(read),pool.submit(read)]
        for f in futures:f.result()
    last=s.dashboard('0')
    unchanged=s.dashboard(last['version'])
    assert unchanged['changed']=={} and unchanged['summary']==last['summary']


def test_dashboard_opt_in_and_old_api(tmp_path,monkeypatch):
    from app import main
    from fastapi.testclient import TestClient
    s=Store(tmp_path/'http.sqlite3')
    monkeypatch.setattr(main,'local_store',s)
    monkeypatch.setattr(main.security,'production',False)
    monkeypatch.delenv('HISAAB_LOCAL_ORIGIN',raising=False)
    with TestClient(main.app,base_url='http://localhost') as c:
        assert c.get('/api/state').json()==s.snapshot()
        data=c.get('/api/state',headers={'X-Hisaab-State-Version':'0','X-Hisaab-Include-Summary':'1'}).json()
        assert data['summary']==s.summary(include_low_stock=False)
        assert data['changed']==s.snapshot()


def test_bounded_dashboard_admission_returns_503_and_recovers(tmp_path):
    import asyncio
    from anyio import Semaphore
    from fastapi import HTTPException
    import pytest
    from app import main
    s=Store(tmp_path/'admission.sqlite3')
    async def scenario():
        gate=Semaphore(1)
        token=main._local_state_admission.set(gate)
        try:
            gate.acquire_nowait()
            with pytest.raises(HTTPException) as caught:
                await main.state(s)
            assert caught.value.status_code==503
            assert caught.value.headers['Retry-After']=='1'
            gate.release()
            assert (await main.state(s)).status_code==200
        finally:
            main._local_state_admission.reset(token)
    asyncio.run(scenario())
