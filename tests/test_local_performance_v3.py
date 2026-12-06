"""Incremental collection reads and bounded catalogue pages."""
from contextlib import closing
import json
import uuid
import pytest
from app.core import Store, Conflict


def test_incremental_snapshot_atomic_and_fresh(tmp_path):
    store=Store(tmp_path/'sync.sqlite3')
    first=store.snapshot_changes('0')
    assert first['changed']==store.snapshot()
    assert store.snapshot_changes(first['version'])=={'version':first['version'],'changed':{}}
    p=store.add_product('Rice','unit',199,10,0)
    second=store.snapshot_changes(first['version'])
    assert set(second['changed'])=={'products'}
    d=store.prepare({'items':[{'product_id':p['id'],'quantity':1}]})
    assert store.snapshot_changes(second['version'])['changed']=={}
    receipt=store.commit(d['draft_id'],True,d['confirmation_token'])
    third=store.snapshot_changes(second['version'])
    assert set(third['changed'])=={'products','sales'}
    assert third['changed']['sales']==[receipt]
    assert store.commit(d['draft_id'],True,d['confirmation_token'])==receipt
    assert store.snapshot_changes(third['version'])['changed']=={}
    with closing(store.connect()) as conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('UPDATE product SET stock=1')
        conn.rollback()
    assert Store(store.path).snapshot_changes(third['version'])['changed']=={}
    assert store.snapshot_changes('bad')['changed']==store.snapshot()


def test_catalogue_cursor_order_and_isolation(tmp_path):
    store=Store(tmp_path/'page.sqlite3')
    p=[store.add_product(n,'unit',100,10,0) for n in ('z','a','B','c','D')]
    store.add_customer('Buyer',0)
    cursor=None; result=[]
    while True:
        page=store.catalogue_page('products',2,cursor)
        result+=page['items'];cursor=page['next_cursor']
        if cursor is None:break
    assert result==store.catalogue('products')
    assert [x['name'] for x in result]==['a','B','c','D','z']
    other=Store(tmp_path/'other.sqlite3')
    with pytest.raises(Conflict):other.catalogue_page('products',2,p[0]['id'])
    with pytest.raises(Conflict):store.catalogue_page('customers',2,p[0]['id'])


def test_local_response_compression_and_delta(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    store=Store(tmp_path/'http.sqlite3')
    for i in range(30):store.add_product(f'Product {i}','unit',199,10,0)
    monkeypatch.setattr(main,'local_store',store)
    monkeypatch.setattr(main.security,'production',False)
    monkeypatch.delenv('HISAAB_LOCAL_ORIGIN',raising=False)
    with TestClient(main.app,base_url='http://localhost') as c:
        full=c.get('/api/state',headers={'Accept-Encoding':'gzip'})
        assert full.headers['content-encoding']=='gzip'
        assert full.json()==store.snapshot()
        assert full.headers['cache-control']=='no-store'
        assert 'Accept-Encoding' in full.headers['vary']
        identity=c.get('/api/state',headers={'Accept-Encoding':'gzip;q=0, *;q=1'})
        assert 'content-encoding' not in identity.headers
        initial=c.get('/api/state',headers={'X-Hisaab-State-Version':'0'}).json()
        delta=c.get('/api/state',headers={'X-Hisaab-State-Version':initial['version']})
        assert delta.json()['changed']=={}
        assert 'content-encoding' not in delta.headers
        assert c.get('/api/catalogue/products?limit=2').json()['next_cursor']
        assert c.get('/api/catalogue/products?limit=101').status_code==422
        assert c.get('/api/state',headers={'X-Hisaab-State-Version':'x'*165}).status_code==400
