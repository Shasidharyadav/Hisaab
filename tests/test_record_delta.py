"""Bounded record deltas: migration, rollback, replay, pruning and restore."""
from contextlib import closing
import sqlite3
import uuid
import pytest
from app.core import Store
from app.local_sync import RECORDS, RETAIN, MAX_PATCH


@pytest.fixture(autouse=True)
def enable_experiment(monkeypatch):
    monkeypatch.setenv('HISAAB_EXPERIMENTAL_RECORD_DELTAS','1')


def merge(snapshot,response):
    state={**snapshot,**response['changed']}
    for kind,patch in response['patches'].items():
        rows={row['id']:row for row in state[kind]}
        for key in patch['deleted']:rows.pop(key,None)
        for row in patch['upserts']:rows[row['id']]=row
        state[kind]=sorted(rows.values(),key=lambda row:row['name'].lower())
    return state


def test_record_delta_sale_replay_and_rollback(tmp_path):
    store=Store(tmp_path/'records.sqlite3')
    p=store.add_product('Rice','unit',199,10,0)
    buyer=store.add_customer('Buyer',10000)
    store.add_product('Tea','unit',300,5,0)
    initial=store.snapshot_records('0')
    assert initial['changed']==store.snapshot() and initial['patches']=={}
    d=store.prepare({'customer_id':buyer['id'],'cash_paise':100,'items':[{'product_id':p['id'],'quantity':2}]})
    result=store.commit(d['draft_id'],True,d['confirmation_token'])
    delta=store.snapshot_records(initial['version'])
    assert set(delta['changed'])=={'sales'}
    assert set(delta['patches'])=={'products','customers'}
    assert len(delta['patches']['products']['upserts'])==1
    assert merge(initial['changed'],delta)==store.snapshot()
    assert store.commit(d['draft_id'],True,d['confirmation_token'])==result
    with closing(store.connect()) as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('UPDATE product SET stock=0')
        c.rollback()
    assert store.snapshot_records(delta['version'])=={'version':delta['version'],'changed':{},'patches':{}}
    assert store.snapshot_changes(initial['version'])['changed']['products']==store.snapshot()['products']


def test_record_delete_rename_and_id_change(tmp_path):
    s=Store(tmp_path/'records.sqlite3')
    a=s.add_product('A','unit',100,10,0)
    b=s.add_product('B','unit',100,10,0)
    initial=s.snapshot_records('0')
    new_id=str(uuid.uuid4())
    with closing(s.connect()) as c,c:
        c.execute('DELETE FROM product WHERE id=?',(a['id'],))
        c.execute('UPDATE product SET id=?,name=? WHERE id=?',(new_id,'Z',b['id']))
    delta=s.snapshot_records(initial['version'])
    assert set(delta['patches']['products']['deleted'])=={a['id'],b['id']}
    assert delta['patches']['products']['upserts'][0]['id']==new_id
    assert merge(initial['changed'],delta)==s.snapshot()


def test_bounded_retention_and_large_patch_fallback(tmp_path):
    s=Store(tmp_path/'records.sqlite3')
    p=s.add_product('Rice','unit',100,10,0)
    start=s.snapshot_records('0')
    with closing(s.connect()) as c,c:
        for i in range(MAX_PATCH+1):c.execute('UPDATE product SET stock=? WHERE id=?',(i,p['id']))
    large=s.snapshot_records(start['version'])
    assert 'products' in large['changed'] and not large['patches']
    with closing(s.connect()) as c,c:
        for i in range(RETAIN+10):c.execute('UPDATE product SET stock=? WHERE id=?',(i,p['id']))
        assert c.execute(f'SELECT COUNT(*) FROM {RECORDS}').fetchone()[0]<=RETAIN
    assert 'products' in s.snapshot_records(start['version'])['changed']
    assert s.snapshot_records('bad')['changed']==s.snapshot()


def test_restore_branch_does_not_alias_future_token(tmp_path):
    s=Store(tmp_path/'records.sqlite3')
    p=s.add_product('Rice','unit',100,10,0)
    backup=tmp_path/'backup.sqlite3'
    with closing(s.connect()) as c, closing(sqlite3.connect(backup)) as dest:
        c.backup(dest)
    s.movement('restock',p['id'],1,str(uuid.uuid4()),True)
    future=s.snapshot_records('0')
    restored=Store(backup)
    restored.movement('restock',p['id'],2,str(uuid.uuid4()),True)
    delta=restored.snapshot_records(future['version'])
    assert 'products' in delta['changed']
    assert delta['changed']['products'][0]['stock']==12


def test_http_record_mode_is_additive(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    s=Store(tmp_path/'records.sqlite3')
    p=s.add_product('Rice','unit',100,10,0)
    monkeypatch.setattr(main,'local_store',s)
    monkeypatch.setattr(main.security,'production',False)
    monkeypatch.delenv('HISAAB_LOCAL_ORIGIN',raising=False)
    with TestClient(main.app,base_url='http://localhost') as c:
        headers={'X-Hisaab-State-Version':'0','X-Hisaab-State-Mode':'records'}
        initial=c.get('/api/state',headers=headers).json()
        s.movement('restock',p['id'],1,str(uuid.uuid4()),True)
        headers['X-Hisaab-State-Version']=initial['version']
        delta=c.get('/api/state',headers=headers)
        assert delta.status_code==200 and delta.json()['patches']['products']['upserts'][0]['stock']==11
        assert 'X-Hisaab-State-Mode' in delta.headers['vary']
        old=c.get('/api/state',headers={'X-Hisaab-State-Version':initial['version']}).json()
        assert 'patches' not in old and old['changed']['products']==s.snapshot()['products']
        assert c.get('/api/state').json()==s.snapshot()
