"""Integration tests run against an isolated Firestore emulator, never production."""
import os, re, uuid, concurrent.futures
import pytest
if not os.getenv('FIRESTORE_EMULATOR_HOST'):
    pytest.skip('Firestore emulator not configured',allow_module_level=True)
from google.cloud import firestore
from app.firestore_store import FirestoreStore
from app.core import Conflict

UNDO_REFUSAL = "Can't undo: this would make the customer's balance negative (payments already recorded)."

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


def test_soft_credit_limit_commits_with_warning(shop):
    p, _, _ = data(shop)
    small = shop.add_customer('Small limit', 1000)
    unlimited = shop.add_customer('No limit')
    assert unlimited['credit_limit'] == 0
    d = shop.prepare({'customer_id': small['id'], 'cash_paise': 0,
                      'items': [{'product_id': p['id'], 'quantity': 1000}]})
    assert d['preview']['can_confirm'] and d['preview']['issues'] == []
    assert d['preview']['warnings'] == ['Over credit limit by ₹50.00']
    commit(shop, d)
    assert shop.read('customers', small['id'])['balance'] == 6000
    free = shop.prepare({'customer_id': unlimited['id'], 'cash_paise': 0,
                         'items': [{'product_id': p['id'], 'quantity': 1000}]})
    assert free['preview']['warnings'] == [] and free['preview']['can_confirm']
    assert shop.prepare_action('restock', p['id'], 1)['preview']['warnings'] == []


def test_set_credit_limit_and_stale_draft(shop):
    p, c, req = data(shop)
    d = shop.prepare(req)
    assert shop.set_credit_limit(c['id'], 5000) == {'id': c['id'], 'name': 'Buyer', 'balance': 0, 'credit_limit': 5000}
    assert shop.read('customers', c['id'])['credit_limit'] == 5000
    with pytest.raises(Conflict):
        commit(shop, d)
    with pytest.raises(Conflict):
        shop.set_credit_limit(c['id'], -1)
    with pytest.raises(Conflict):
        shop.set_credit_limit(str(uuid.uuid4()), 1)
    other = FirestoreStore(shop.db, str(uuid.uuid4()), 'owner-b')
    with pytest.raises(Conflict):
        other.set_credit_limit(c['id'], 1)


def test_void_sale_restores_stock_balance_and_totals(shop):
    p, c, req = data(shop)
    kept = commit(shop, shop.prepare({'customer_id': c['id'], 'cash_paise': 0,
                                      'items': [{'product_id': p['id'], 'quantity': 500}]}))
    receipt = commit(shop, shop.prepare(req))  # 12000 total, 10000 cash, 2000 credit
    before = shop.summary(include_low_stock=False)
    assert before['sale_count'] == 2 and before['outstanding'] == 5000
    result = shop.void_sale(receipt['transaction_id'], ' Wrong item ', 'undo-1')
    assert result == {'sale_id': receipt['transaction_id'], 'voided': True, 'credit_reversed': 2000,
                      'restored': [{'product_id': p['id'], 'name': 'Rice', 'quantity': 2000, 'unit': 'g'}]}
    assert shop.read('products', p['id'])['stock'] == 4500
    assert shop.read('customers', c['id'])['balance'] == 3000
    after = shop.summary(include_low_stock=False)
    assert after['sale_count'] == 1 and after['total_sales'] == kept['sale']['total'] == 3000
    assert after['cash_sales'] == 0 and after['credit_sales'] == 3000 and after['outstanding'] == 3000
    assert after['repayments'] == before['repayments']
    stored = next(s for s in shop.recent('sales') if s['transaction_id'] == receipt['transaction_id'])
    assert stored['sale'] == receipt['sale'] and stored['void_reason'] == 'Wrong item'
    assert stored['voided_by'] == 'owner-a' and stored['voided_at']
    reversal = next(m for m in shop.recent('movements') if m['kind'] == 'void')
    assert reversal['sale_id'] == receipt['transaction_id'] and reversal['entity_id'] == c['id']
    # Idempotent replay, double undo and request reuse.
    assert shop.void_sale(receipt['transaction_id'], 'Wrong item', 'undo-1') == result
    assert shop.summary(include_low_stock=False) == after
    with pytest.raises(Conflict, match='Sale already undone'):
        shop.void_sale(receipt['transaction_id'], 'Again', 'undo-2')
    with pytest.raises(Conflict, match='Request ID already used'):
        shop.void_sale(kept['transaction_id'], 'Other', 'undo-1')
    colleague = FirestoreStore(shop.db, shop.shop.id, 'owner-b')
    with pytest.raises(Conflict):
        colleague.void_sale(receipt['transaction_id'], 'Wrong item', 'undo-1')
    foreign = FirestoreStore(shop.db, str(uuid.uuid4()), 'owner-a')
    with pytest.raises(Conflict, match='Unknown sale'):
        foreign.void_sale(kept['transaction_id'], 'Cross tenant', 'undo-3')
    assert shop.read('products', p['id'])['stock'] == 4500


def test_void_walk_in_and_negative_balance_guard(shop):
    p, c, _ = data(shop)
    walk_in = commit(shop, shop.prepare({'items': [{'product_id': p['id'], 'quantity': 100}]}))
    assert shop.void_sale(walk_in['transaction_id'], 'Mistake', 'w1')['credit_reversed'] == 0
    credit = commit(shop, shop.prepare({'customer_id': c['id'], 'cash_paise': 0,
                                        'items': [{'product_id': p['id'], 'quantity': 1000}]}))
    shop.movement('repayment', c['id'], 6000, str(uuid.uuid4()), True)
    with pytest.raises(Conflict, match=re.escape(UNDO_REFUSAL)):
        shop.void_sale(credit['transaction_id'], 'Mistake', 'w2')
    assert shop.summary(include_low_stock=False)['sale_count'] == 1


def test_customer_ledger_from_firestore(shop):
    p, c, req = data(shop)
    other = shop.add_customer('Other', 0)
    first = commit(shop, shop.prepare(req))
    commit(shop, shop.prepare({'customer_id': other['id'], 'cash_paise': 0,
                               'items': [{'product_id': p['id'], 'quantity': 100}]}))
    shop.movement('repayment', c['id'], 500, str(uuid.uuid4()), True)
    shop.movement('restock', p['id'], 100, str(uuid.uuid4()), True)
    second = commit(shop, shop.prepare({'customer_id': c['id'], 'cash_paise': 0,
                                        'items': [{'product_id': p['id'], 'quantity': 500}]}))
    shop.void_sale(second['transaction_id'], 'Wrong customer', 'l1')
    ledger = shop.customer_ledger(c['id'])
    assert ledger['customer'] == {'id': c['id'], 'name': 'Buyer', 'balance': 1500, 'credit_limit': 100000}
    assert [e['kind'] for e in ledger['entries']] == ['void', 'sale', 'repayment', 'sale']
    void, voided, repayment, sale = ledger['entries']
    assert sale == {'at': sale['at'], 'kind': 'sale', 'sale_id': first['transaction_id'], 'total': 12000,
                    'cash': 10000, 'credit': 2000, 'summary': 'Rice 2 kg', 'voided': False}
    assert repayment['total'] == repayment['credit'] == 500 and repayment['summary'] == 'Payment received'
    assert voided['voided'] is True and voided['summary'] == 'Rice 500 g'
    assert void['summary'] == 'Undo: Wrong customer' and void['credit'] == 3000
    assert len(shop.customer_ledger(c['id'], limit=1)['entries']) == 1
    with pytest.raises(Conflict):
        shop.customer_ledger(str(uuid.uuid4()))
    foreign = FirestoreStore(shop.db, str(uuid.uuid4()), 'owner-a')
    with pytest.raises(Conflict):
        foreign.customer_ledger(c['id'])


def test_record_tools_create_customer_then_sale(shop):
    from hisaab_agent.tools import ToolRegistry
    data(shop)
    registry = ToolRegistry(shop, single_draft=True)
    created = registry.invoke('add_customer_by_name', {'name': 'Ramesh'})
    assert created['customer']['credit_limit'] == 0
    assert 'already exists' in registry.invoke('add_customer_by_name', {'name': 'RAMESH'})['error']
    sale = registry.invoke('prepare_sale_by_name', {'customer_name': 'Ramesh', 'cash_rupees': '0',
                                                    'items': [{'name': 'Rice', 'quantity': '1', 'unit': 'kg'}]})
    assert sale['preview']['customer_id'] == created['customer']['id']
    added = ToolRegistry(shop, single_draft=True).invoke('add_product_by_name', {
        'name': 'Sugar', 'unit': 'kg', 'price_rupees': '45', 'opening_stock': '2.5', 'low_stock_alert': '1'})
    product = added['product']
    assert (product['unit'], product['price'], product['stock'], product['threshold']) == ('g', 4500, 0, 1000)
    assert shop.read('products', product['id'])['stock'] == 0
    receipt = added['restock_draft']
    assert receipt['kind'] == 'movement' and 'confirmation_token' not in receipt
    assert (receipt['preview']['entity_id'], receipt['preview']['amount']) == (product['id'], 2500)
    assert 'already exists' in registry.invoke('add_product_by_name', {'name': 'rice', 'unit': 'kg',
                                                                       'price_rupees': '1', 'opening_stock': '1'})['error']


def test_update_customer_renames_with_names_index(shop):
    from app.firestore_store import digest
    p, c, req = data(shop)
    other = shop.add_customer('Asha')
    pending = shop.prepare(req)
    updated = shop.update_customer(c['id'], {'name': ' Buyer Two ', 'phone': '+91 98450-12345', 'credit_limit': 5000})
    assert updated == {'id': c['id'], 'name': 'Buyer Two', 'balance': 0, 'credit_limit': 5000, 'phone': '+91 98450-12345'}
    # The rename moved the uniqueness entry in the same transaction.
    names = shop.col('names')
    assert not names.document(digest('customers:buyer')).get().exists
    assert names.document(digest('customers:buyer two')).get().to_dict() == {'id': c['id']}
    assert shop.find_exact_name('customers', 'buyer two')['id'] == c['id']
    assert shop.find_exact_name('customers', 'buyer') is None
    with pytest.raises(Conflict):
        commit(shop, pending)  # the customer changed under the draft
    with pytest.raises(Conflict, match='already exists'):
        shop.update_customer(c['id'], {'name': 'ASHA'})
    assert shop.read('customers', c['id'])['name'] == 'Buyer Two'
    assert names.document(digest('customers:asha')).get().to_dict() == {'id': other['id']}
    # Case-only rename keeps the same entry; clearing the phone stores '' (as new customers have).
    assert shop.update_customer(c['id'], {'name': 'BUYER TWO', 'phone': ''}) == {
        'id': c['id'], 'name': 'BUYER TWO', 'balance': 0, 'credit_limit': 5000}
    assert shop.read('customers', c['id'])['phone'] == ''
    assert other['phone'] == shop.read('customers', other['id'])['phone'] == ''
    assert names.document(digest('customers:buyer two')).get().to_dict() == {'id': c['id']}
    assert shop.add_customer('Buyer')['name'] == 'Buyer'  # old name is free again
    for bad in ({}, {'balance': 1}, {'phone': 'call me'}, {'credit_limit': -1}, {'name': ''}):
        with pytest.raises(Conflict):
            shop.update_customer(c['id'], bad)
    with pytest.raises(Conflict, match='Unknown customer'):
        shop.update_customer(str(uuid.uuid4()), {'credit_limit': 1})
    foreign = FirestoreStore(shop.db, str(uuid.uuid4()), 'owner-a')
    with pytest.raises(Conflict):
        foreign.update_customer(c['id'], {'credit_limit': 1})


def test_rename_keeps_past_sales_and_ledger(shop):
    p, c, req = data(shop)
    receipt = commit(shop, shop.prepare(req))
    shop.update_customer(c['id'], {'name': 'Buyer Two'})
    assert shop.recent('sales')[0]['sale']['customer'] == 'Buyer'
    ledger = shop.customer_ledger(c['id'])
    assert ledger['customer']['name'] == 'Buyer Two'
    assert [e['sale_id'] for e in ledger['entries']] == [receipt['transaction_id']]


def test_delete_customer_needs_zero_balance_and_frees_name(shop):
    from app.firestore_store import digest
    p, c, req = data(shop)
    receipt = commit(shop, shop.prepare(req))  # 2000 paise on credit
    assert shop.summary(include_low_stock=False)['customer_count'] == 1
    with pytest.raises(Conflict, match=re.escape('Collect or clear the ₹20.00 balance before deleting')):
        shop.delete_customer(c['id'])
    shop.movement('repayment', c['id'], 2000, str(uuid.uuid4()), True)
    pending = shop.prepare({'customer_id': c['id'], 'cash_paise': 0, 'items': [{'product_id': p['id'], 'quantity': 1}]})
    assert shop.delete_customer(c['id']) == {'deleted': c['id']}
    assert shop.read('customers', c['id']) is None
    assert not shop.col('names').document(digest('customers:buyer')).get().exists
    after = shop.summary(include_low_stock=False)
    assert after['customer_count'] == 0 and after['sale_count'] == 1 and after['outstanding'] == 0
    with pytest.raises(Conflict):
        commit(shop, pending)
    # Past sales still render from the stored receipt (with the recorded name).
    sale = shop.recent('sales')[0]
    assert sale['transaction_id'] == receipt['transaction_id'] and sale['sale']['customer'] == 'Buyer'
    with pytest.raises(Conflict, match='Unknown customer'):
        shop.delete_customer(c['id'])
    with pytest.raises(Conflict):
        shop.customer_ledger(c['id'])
    again = shop.add_customer('Buyer')
    assert shop.customer_ledger(again['id'])['entries'] == []
    assert shop.summary(include_low_stock=False)['customer_count'] == 1
