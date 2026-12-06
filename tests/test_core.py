import pytest,uuid
from app.core import Store,Conflict
@pytest.fixture
def data(tmp_path):
    s=Store(tmp_path/'test.sqlite3')
    a=s.add_product('Test flour','g',5000,5000,3500)
    m=s.add_product('Test milk','ml',5000,3000,2500)
    c=s.add_customer('Test buyer',100000)
    return s,a,m,c
def req(data,cash=10000):
    _,a,m,c=data
    return {'customer_id':c['id'],'items':[{'product_id':a['id'],'quantity':2000},{'product_id':m['id'],'quantity':1000}],'cash_paise':cash}
def confirm(s,d): return s.commit(d['draft_id'],True,d['confirmation_token'])
def test_empty_start(tmp_path):
    s=Store(tmp_path/'empty.sqlite3'); assert s.snapshot()['products']==[] and s.snapshot()['customers']==[]
def test_draft_no_write(data):
    s,*_=data; before=s.snapshot(); d=s.prepare(req(data)); assert d['preview']['total']==15000; assert s.snapshot()==before
    with pytest.raises(Conflict): s.commit(d['draft_id'],False,d['confirmation_token'])
    with pytest.raises(Conflict): s.commit(d['draft_id'],True,'wrong')
    assert s.snapshot()==before
def test_atomic_idempotent(data):
    s,a,m,c=data; d=s.prepare(req(data)); first=confirm(s,d); assert first==confirm(s,d)
    snap=s.snapshot(); assert snap['customers'][0]['balance']==5000; assert len(snap['sales'])==1
    assert {p['id']:p['stock'] for p in snap['products']}=={a['id']:3000,m['id']:2000}; assert len(snap['events'])==2
def test_credit_limit_warns_without_blocking(data):
    s,a,m,c=data; low=s.add_customer('Low limit',100)
    r=req(data,0); r['customer_id']=low['id']; d=s.prepare(r)
    assert d['preview']['can_confirm'] and d['preview']['issues']==[]
    assert d['preview']['warnings']==['Over credit limit by ₹149.00']
    confirm(s,d)
    assert len(s.snapshot()['sales'])==1
def test_stale(data):
    s,*_=data; a=s.prepare(req(data)); b=s.prepare(req(data)); confirm(s,a)
    with pytest.raises(Conflict): confirm(s,b)
def test_duplicate_quantity(data):
    s,a,*_=data; r=req(data); r['items']=[{'product_id':a['id'],'quantity':3000}]*2
    d=s.prepare(r); assert not d['preview']['can_confirm']
def test_walk_in_cash(data):
    s,*_=data; r=req(data); r['customer_id']=None; r['cash_paise']=None
    d=s.prepare(r); assert d['preview']['credit']==0; confirm(s,d)
def test_repay_and_restock(data):
    s,a,m,c=data; confirm(s,s.prepare(req(data))); rid=str(uuid.uuid4())
    p=s.movement('repayment',c['id'],1000,rid,True)
    assert p==s.movement('repayment',c['id'],1000,rid,True)
    with pytest.raises(Conflict): s.movement('repayment',c['id'],2000,rid,True)
    s.movement('restock',a['id'],1000,str(uuid.uuid4()),True)
    assert s.summary()['outstanding']==4000; assert s.summary()['repayments']==1000
def test_invalid_inputs(data):
    s,*_=data; r=req(data); r['items'][0]['quantity']=-1
    with pytest.raises(Conflict): s.prepare(r)
    with pytest.raises(Conflict): s.add_product('Bad','unit',-1,0,0)

def test_cancel_invalidates_confirmation(data):
    s,*_=data; d=s.prepare(req(data)); s.cancel(d['draft_id'],d['confirmation_token'])
    with pytest.raises(Conflict): confirm(s,d)
    assert not s.snapshot()['sales']
