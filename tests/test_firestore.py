"""Integration tests run against an isolated Firestore emulator, never production."""
import os, uuid, concurrent.futures
import pytest
if not os.getenv('FIRESTORE_EMULATOR_HOST'):
    pytest.skip('Firestore emulator not configured',allow_module_level=True)
from google.cloud import firestore
from app.firestore_store import FirestoreStore
from app.core import Conflict

@pytest.fixture
def shop():
    db=firestore.Client(project='hisaab-test')
    return FirestoreStore(db,str(uuid.uuid4()),'owner-a')

def data(s):
    p=s.add_product('Rice','g',6000,5000,1000)
    c=s.add_customer('Buyer',100000)
    return p,c,{'customer_id':c['id'],'items':[{'product_id':p['id'],'quantity':2000}],'cash_paise':10000}
def commit(s,d): return s.commit(d['draft_id'],True,d['confirmation_token'])

def test_atomic_idempotent_and_totals(shop):
    p,c,req=data(shop);d=shop.prepare(req)
    with pytest.raises(Conflict): shop.commit(d['draft_id'],False,d['confirmation_token'])
    with pytest.raises(Conflict): shop.commit(d['draft_id'],True,'wrong')
    first=commit(shop,d);assert first==commit(shop,d)
    assert shop.summary()['total_sales']==12000
    assert shop.summary()['outstanding']==2000
    assert shop.snapshot()['products'][0]['stock']==3000
    rid=str(uuid.uuid4())
    x=shop.movement('repayment',c['id'],1000,rid,True)
    assert x==shop.movement('repayment',c['id'],1000,rid,True)
    assert shop.summary()['outstanding']==1000

def test_actor_and_tenant_isolation(shop):
    p,c,req=data(shop);d=shop.prepare(req)
    other=FirestoreStore(shop.db,str(uuid.uuid4()),'owner-b')
    assert other.snapshot()['products']==[]
    with pytest.raises(Conflict): other.prepare(req)
    colleague=FirestoreStore(shop.db,shop.shop.id,'owner-b')
    with pytest.raises(Conflict): commit(colleague,d)
    shop.cancel(d['draft_id'],d['confirmation_token'])
    with pytest.raises(Conflict): commit(shop,d)

def test_concurrent_commit(shop):
    p,c,req=data(shop);a=shop.prepare(req);b=shop.prepare(req)
    def attempt(d):
        try: commit(shop,d);return True
        except Conflict:return False
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(attempt,[a,b]))
    assert sorted(results)==[False,True]
    assert shop.summary()['sale_count']==1

def test_unique_names_and_quota(shop):
    shop.add_product('Rice','unit',100,10,2)
    with pytest.raises(Conflict):shop.add_product('RICE','unit',100,10,2)
    shop.consume_ai_quota('text',1)
    with pytest.raises(Conflict):shop.consume_ai_quota('text',1)

def test_agent_movement_context_and_workflows(shop):
    from hisaab_agent.tools import ToolRegistry
    p,c,req=data(shop)
    r=ToolRegistry(shop);d=r.invoke('prepare_restock',{'product_id':p['id'],'quantity':1000})
    assert d['preview']['can_confirm'] and 'confirmation_token' not in d
    t=r.draft
    colleague=FirestoreStore(shop.db,shop.shop.id,'other-user')
    with pytest.raises(Conflict):colleague.commit_action(t['draft_id'],True,t['confirmation_token'])
    result=shop.commit_action(t['draft_id'],True,t['confirmation_token'])
    assert result==shop.commit_action(t['draft_id'],True,t['confirmation_token'])
    r.finish()
    assert shop.load_agent_context()['last_product_id']==p['id']
    assert colleague.load_agent_context()=={}
    assert shop.workflows()[0]['steps']
    assert shop.claim_proactive_day() and not shop.claim_proactive_day()
    shop.clear_agent_context();assert shop.load_agent_context()=={}

def test_distributed_login_quota_and_token_revocation(monkeypatch):
    from app.auth_guard import AuthGuard,LoginLimit
    monkeypatch.setenv('HISAAB_LOGIN_ACCOUNT_LIMIT','2')
    monkeypatch.setenv('HISAAB_LOGIN_GLOBAL_LIMIT','3')
    db=firestore.Client(project='hisaab-auth-'+uuid.uuid4().hex[:12])
    one=AuthGuard(db);two=AuthGuard(db)
    one.consume('a@example.invalid')
    two.consume(' A@EXAMPLE.INVALID ')
    with pytest.raises(LoginLimit):one.consume('a@example.invalid')
    two.consume('b@example.invalid')
    with pytest.raises(LoginLimit):one.consume('c@example.invalid')
    assert not one.revoked('test-session')
    two.revoke('test-session')
    assert one.revoked('test-session')
    assert not one.revoked('another-session')
    assert not any('test-session' in s.id for s in db.collection('revoked_sessions').stream())


@pytest.mark.parametrize('wrapped', [False, True])
def test_contention_is_translated_without_an_extra_transaction(shop, monkeypatch, wrapped):
    from google.api_core.exceptions import Aborted
    from app.core import TransactionBusy

    calls = []

    def transactional(_callback):
        def run(transaction):
            calls.append(transaction)
            try:
                raise Aborted('Synthetic contention')
            except Aborted as exc:
                if wrapped:
                    raise ValueError('Synthetic SDK retry exhaustion') from exc
                raise
        return run

    monkeypatch.setattr(firestore, 'transactional', transactional)
    with pytest.raises(TransactionBusy):
        shop.tx(lambda _transaction: None)
    assert len(calls) == 1


def test_unrelated_transaction_value_error_is_preserved(shop):
    def invalid(_transaction):
        raise ValueError('Unrelated application error')

    with pytest.raises(ValueError, match='Unrelated application error'):
        shop.tx(invalid)


def test_name_based_sale_uses_scoped_index_and_batch_versions(shop, monkeypatch):
    from hisaab_agent.tools import ToolRegistry

    rice, customer, _ = data(shop)
    milk = shop.add_product('Milk', 'ml', 4000, 3000, 50)
    foreign = FirestoreStore(shop.db, str(uuid.uuid4()), 'other-owner')
    foreign.add_product('Foreign only', 'unit', 100, 5, 0)
    foreign_rice = foreign.add_product('Rice', 'g', 9000, 5000, 1000)

    def unexpected(_kind):
        pytest.fail('Exact local names should use the tenant index')

    monkeypatch.setattr(shop, 'catalogue', unexpected)
    registry = ToolRegistry(shop, single_draft=True)
    result = registry.invoke('prepare_sale_by_name', {
        'customer_name': 'buyer',
        'cash_rupees': '10',
        'items': [
            {'name': 'RICE', 'quantity': '0.5', 'unit': 'kg'},
            {'name': ' rice ', 'quantity': '500', 'unit': 'g'},
            {'name': 'Milk', 'quantity': '0.5', 'unit': 'l'},
        ],
    })
    assert registry.catalogue_index_lookups == 3 and registry.catalogue_cache_hits == 1
    assert result['preview']['total'] == 8000
    assert {item['product_id'] for item in result['preview']['items']} == {rice['id'], milk['id']}
    assert shop.find_exact_name('products', 'foreign only') is None
    assert foreign.find_exact_name('customers', 'buyer') is None
    other_matches = ToolRegistry(foreign).invoke('search_products', {'query': 'Rice'})['matches']
    assert [match['id'] for match in other_matches] == [foreign_rice['id']]
    assert shop.read('customers', customer['id'])['balance'] == 0

    movement = shop.prepare_action('restock', milk['id'], 100)
    shop.commit_action(movement['draft_id'], True, movement['confirmation_token'])
    with pytest.raises(Conflict, match='Business state changed'):
        commit(shop, registry.draft)
    assert shop.summary(include_low_stock=False)['sale_count'] == 0


def test_gateway_passes_actor_role_to_registry(shop):
    from app.security import Principal, Security
    from hisaab_agent.tools import ToolRegistry

    gateway = Security.__new__(Security)
    gateway.db = shop.db
    store = gateway.store_for(Principal(uid='operator', shop_id=shop.shop.id, role='operator'))
    tools = ToolRegistry(store).interactive_tools()
    assert 'prepare_sale_by_name' in tools
    assert 'prepare_repayment_by_name' not in tools


def test_restock_does_not_touch_financial_totals(shop, monkeypatch):
    p, _, _ = data(shop)
    before = shop.summary(include_low_stock=False)
    def unexpected():
        pytest.fail('Restock accessed unrelated financial totals document')
    with monkeypatch.context() as patch:
        patch.setattr(shop, 'totals', unexpected)
        rid = str(uuid.uuid4())
        first = shop.movement('restock', p['id'], 100, rid, True)
        assert first == shop.movement('restock', p['id'], 100, rid, True)
        draft = shop.prepare_action('restock', p['id'], 200)
        result = shop.commit_action(draft['draft_id'], True, draft['confirmation_token'])
        assert result == shop.commit_action(draft['draft_id'], True, draft['confirmation_token'])
    assert shop.summary(include_low_stock=False) == before
    assert shop.read('products', p['id'])['stock'] == p['stock'] + 300


def test_parallel_shops_keep_balances_and_receipts_isolated(shop):
    shops = [FirestoreStore(shop.db, str(uuid.uuid4()), f'owner-{i}') for i in range(4)]
    def activity(s):
        p = s.add_product('Same item', 'unit', 199, 10, 0)
        for _ in range(3):
            d = s.prepare({'items': [{'product_id': p['id'], 'quantity': 1}]})
            receipt = commit(s, d)
            assert receipt == commit(s, d)
        return p, d
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(activity, shops))
    for i, s in enumerate(shops):
        p, _ = records[i]
        assert s.summary(include_low_stock=False)['total_sales'] == 597
        assert s.read('products', p['id'])['stock'] == 7
        foreign_product, foreign_draft = records[(i+1) % len(shops)]
        assert s.read('products', foreign_product['id']) is None
        with pytest.raises(Conflict):
            commit(s, foreign_draft)


def test_catalogue_pages_are_shop_scoped(shop):
    other=FirestoreStore(shop.db,str(uuid.uuid4()),'other')
    foreign=other.add_product('Hidden','unit',100,1,0)
    for name in ('C','A','B','D','E'):
        shop.add_product(name,'unit',100,1,0)
    first=shop.catalogue_page('products',2)
    assert [x['name'] for x in first['items']]==['A','B']
    second=shop.catalogue_page('products',2,first['next_cursor'])
    assert [x['name'] for x in second['items']]==['C','D']
    last=shop.catalogue_page('products',2,second['next_cursor'])
    assert [x['name'] for x in last['items']]==['E'] and last['next_cursor'] is None
    with pytest.raises(Conflict):
        shop.catalogue_page('products',2,foreign['id'])
