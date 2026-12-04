import pytest
from app.core import Store, Conflict
@pytest.fixture
def s(tmp_path): return Store(tmp_path/'test.sqlite3')
def req(cash=10000): return {'customer_id':'ramesh','items':[{'product_id':'atta','quantity':2000},{'product_id':'milk','quantity':1000}],'cash_paise':cash}
def test_draft_does_not_write(s):
    before=s.snapshot(); d=s.prepare(req()); assert d['preview']['total']==15000; assert s.snapshot()==before
    with pytest.raises(Conflict): s.commit(d['draft_id'],False)
    assert s.snapshot()==before
def test_credit_limit(s):
    d=s.prepare(req(0)); assert not d['preview']['can_confirm']
    with pytest.raises(Conflict): s.commit(d['draft_id'],True)
    assert not s.snapshot()['sales']
def test_atomic_idempotent(s):
    d=s.prepare(req()); a=s.commit(d['draft_id'],True); b=s.commit(d['draft_id'],True); assert a==b
    snap=s.snapshot(); assert snap['customers'][0]['balance']==100000; assert len(snap['sales'])==1
    assert {p['id']:p['stock'] for p in snap['products']}=={'atta':3000,'milk':2000}; assert len(snap['events'])==2
def test_stale_draft(s):
    a=s.prepare(req()); b=s.prepare(req()); s.commit(a['draft_id'],True)
    with pytest.raises(Conflict): s.commit(b['draft_id'],True)
    assert len(s.snapshot()['sales'])==1
def test_duplicate_item_stock(s):
    r=req(); r['items']=[{'product_id':'atta','quantity':3000}]*2
    d=s.prepare(r); assert not d['preview']['can_confirm']
def test_unknown_and_negative(s):
    r=req(); r['items'][0]['product_id']='unknown'
    with pytest.raises(Conflict): s.prepare(r)
    r=req(); r['items'][0]['quantity']=-1
    with pytest.raises(Conflict): s.prepare(r)
