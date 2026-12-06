"""Customer edit/delete and the similar-name check on create (SQLite store + HTTP).

Firestore parity tests for the same behaviour live in tests/test_firestore.py (emulator only).
"""
import inspect
import sqlite3
import uuid
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import main
from app.core import Conflict, Store


@pytest.fixture
def shop(tmp_path):
    store = Store(tmp_path / 'customers.sqlite3')
    rice = store.add_product('Rice', 'g', 6000, 10000, 1000)
    ravi = store.add_customer('Ravi Kumar', 100000)
    return store, rice, ravi


def sell(store, product, quantity, customer=None, cash=None):
    draft = store.prepare({'customer_id': customer['id'] if customer else None, 'cash_paise': cash,
                           'items': [{'product_id': product['id'], 'quantity': quantity}]})
    return store.commit(draft['draft_id'], True, draft['confirmation_token'])


# update_customer ------------------------------------------------------------

def test_update_customer_name_phone_and_limit(shop):
    store, _, ravi = shop
    # New customers carry an empty phone, and the stored row equals what add_customer returned.
    assert ravi['phone'] == '' and store.read('customers', ravi['id']) == ravi
    updated = store.update_customer(ravi['id'], {'name': '  Ravi K ', 'phone': '+91 98450-12345', 'credit_limit': 5000})
    assert updated == {'id': ravi['id'], 'name': 'Ravi K', 'balance': 0, 'credit_limit': 5000, 'phone': '+91 98450-12345'}
    row = store.read('customers', ravi['id'])
    assert (row['name'], row['phone'], row['credit_limit']) == ('Ravi K', '+91 98450-12345', 5000)
    # Partial update keeps the other fields; clearing the phone removes it from the public record.
    assert store.update_customer(ravi['id'], {'credit_limit': 0})['phone'] == '+91 98450-12345'
    cleared = store.update_customer(ravi['id'], {'phone': ''})
    assert cleared == {'id': ravi['id'], 'name': 'Ravi K', 'balance': 0, 'credit_limit': 0}
    # The new name is findable and the old one is free again.
    assert store.find_exact_name('customers', 'ravi k')['id'] == ravi['id']
    assert store.find_exact_name('customers', 'ravi kumar') is None
    assert store.add_customer('Ravi Kumar')['name'] == 'Ravi Kumar'


def test_update_customer_refuses_taken_name_and_bad_input(shop):
    store, _, ravi = shop
    store.add_customer('Asha')
    with pytest.raises(Conflict, match='already exists'):
        store.update_customer(ravi['id'], {'name': 'ASHA'})
    assert store.read('customers', ravi['id'])['name'] == 'Ravi Kumar'
    # Renaming to a different case of its own name is allowed.
    assert store.update_customer(ravi['id'], {'name': 'RAVI KUMAR'})['name'] == 'RAVI KUMAR'
    for changes in ({}, {'balance': 0}, {'name': ''}, {'name': 'x' * 121}, {'name': 5},
                    {'phone': 'call me'}, {'phone': '9' * 21}, {'phone': 98450}, {'phone': '---'},
                    {'credit_limit': -1}, {'credit_limit': '5'}, {'credit_limit': True}):
        with pytest.raises(Conflict):
            store.update_customer(ravi['id'], changes)
    with pytest.raises(Conflict, match='Unknown customer'):
        store.update_customer(str(uuid.uuid4()), {'credit_limit': 1})
    with pytest.raises(Conflict):
        store.update_customer('not-a-uuid', {'credit_limit': 1})


def test_rename_keeps_past_sales_and_ledger(shop):
    store, rice, ravi = shop
    receipt = sell(store, rice, 1000, ravi, cash=0)
    store.update_customer(ravi['id'], {'name': 'Ravi K'})
    # Past sales keep the name they were recorded with; the ledger follows the customer ID.
    assert store.recent('sales')[0]['sale']['customer'] == 'Ravi Kumar'
    ledger = store.customer_ledger(ravi['id'])
    assert ledger['customer']['name'] == 'Ravi K' and ledger['customer']['balance'] == 6000
    assert [e['sale_id'] for e in ledger['entries']] == [receipt['transaction_id']]
    # New drafts carry the new name.
    draft = store.prepare({'customer_id': ravi['id'], 'cash_paise': 0, 'items': [{'product_id': rice['id'], 'quantity': 1}]})
    assert draft['preview']['customer'] == 'Ravi K'


def test_rename_invalidates_pending_draft(shop):
    store, rice, ravi = shop
    draft = store.prepare({'customer_id': ravi['id'], 'cash_paise': 0, 'items': [{'product_id': rice['id'], 'quantity': 1000}]})
    store.update_customer(ravi['id'], {'name': 'Ravi K'})
    with pytest.raises(Conflict, match='Business state changed'):
        store.commit(draft['draft_id'], True, draft['confirmation_token'])


def test_old_database_gains_phone_column(tmp_path):
    path = tmp_path / 'old.sqlite3'
    with closing(sqlite3.connect(path)) as c, c:
        c.execute('CREATE TABLE customer(id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, '
                  'balance INTEGER NOT NULL, credit_limit INTEGER NOT NULL)')
        c.execute("INSERT INTO customer VALUES('6f1c1f53-8a5e-4b8e-9d7f-0a1b2c3d4e5f','Old',0,0)")
    store = Store(path)
    assert store.read('customers', '6f1c1f53-8a5e-4b8e-9d7f-0a1b2c3d4e5f')['phone'] == ''
    assert store.update_customer('6f1c1f53-8a5e-4b8e-9d7f-0a1b2c3d4e5f', {'phone': '12345'})['phone'] == '12345'
    assert store.add_customer('New')['name'] == 'New'


# delete_customer ------------------------------------------------------------

def test_delete_customer_requires_zero_balance(shop):
    store, rice, ravi = shop
    receipt = sell(store, rice, 1000, ravi, cash=0)  # ₹60 on credit
    with pytest.raises(Conflict, match=r'Collect or clear the ₹60\.00 balance before deleting'):
        store.delete_customer(ravi['id'])
    assert store.read('customers', ravi['id']) is not None
    store.movement('repayment', ravi['id'], 6000, str(uuid.uuid4()), True)
    assert store.delete_customer(ravi['id']) == {'deleted': ravi['id']}
    assert store.read('customers', ravi['id']) is None
    assert store.find_exact_name('customers', 'ravi kumar') is None
    assert [c['name'] for c in store.snapshot()['customers']] == []
    # History of past sales still renders from the stored receipt; totals are unchanged.
    sale = store.recent('sales')[0]
    assert sale['transaction_id'] == receipt['transaction_id'] and sale['sale']['customer'] == 'Ravi Kumar'
    summary = store.summary(include_low_stock=False)
    assert summary['sale_count'] == 1 and summary['outstanding'] == 0 and summary['repayments'] == 6000
    # The name can be reused by a new customer, who starts with an empty ledger.
    again = store.add_customer('Ravi Kumar')
    assert store.customer_ledger(again['id'])['entries'] == []
    with pytest.raises(Conflict, match='Unknown customer'):
        store.customer_ledger(ravi['id'])
    with pytest.raises(Conflict, match='Unknown customer'):
        store.delete_customer(ravi['id'])


def test_delete_invalidates_pending_draft(shop):
    store, rice, ravi = shop
    draft = store.prepare({'customer_id': ravi['id'], 'cash_paise': 0, 'items': [{'product_id': rice['id'], 'quantity': 1000}]})
    store.delete_customer(ravi['id'])
    with pytest.raises(Conflict):
        store.commit(draft['draft_id'], True, draft['confirmation_token'])
    assert store.read('products', rice['id'])['stock'] == 10000


def test_firestore_store_has_matching_customer_methods():
    pytest.importorskip('google.cloud.firestore')
    from app.firestore_store import FirestoreStore
    for method in ('update_customer', 'delete_customer'):
        local = inspect.signature(getattr(Store, method))
        cloud = inspect.signature(getattr(FirestoreStore, method))
        assert list(local.parameters) == list(cloud.parameters), method


# HTTP -----------------------------------------------------------------------

class FakeSecurity:
    production = True
    origin = 'https://hisaab.example'

    def __init__(self, store):
        self.store = store
        self.role = 'owner'

    def origin_ok(self, origin):
        return origin == self.origin

    def authenticate(self, cookie):
        from app.security import Principal
        if cookie != 'a':
            raise PermissionError()
        return Principal('a', 'a', self.role)

    def store_for(self, principal):
        return self.store


@pytest.fixture
def http(shop, monkeypatch):
    from app.security import COOKIE
    security = FakeSecurity(shop[0])
    monkeypatch.setattr(main, 'security', security)
    client = TestClient(main.app, base_url='https://hisaab.example')
    client.cookies.set(COOKIE, 'a')
    client.headers['Origin'] = 'https://hisaab.example'
    return client, security, shop


def test_http_create_customer_similar_name_needs_confirmation(http):
    client, _, (store, *_ ) = http
    r = client.post('/api/customers', json={'name': 'Ravi Kumaar'})
    assert r.status_code == 409
    assert r.json() == {'detail': 'Similar customer exists', 'similar': ['Ravi Kumar']}
    assert [c['name'] for c in store.catalogue('customers')] == ['Ravi Kumar']
    r = client.post('/api/customers', json={'name': 'Ravi Kumaar', 'confirm_similar': True})
    assert r.status_code == 200 and r.json()['name'] == 'Ravi Kumaar'
    # Unrelated names need no confirmation; exact duplicates are still refused outright.
    assert client.post('/api/customers', json={'name': 'Meena'}).status_code == 200
    dup = client.post('/api/customers', json={'name': 'ravi kumar', 'confirm_similar': True})
    assert dup.status_code == 409 and 'already exists' in dup.json()['detail']
    assert client.post('/api/customers', json={'name': 'X', 'confirm_similar': 'yes'}).status_code == 422


def test_http_patch_and_delete_customer(http):
    client, security, (store, rice, ravi) = http
    path = f"/api/customers/{ravi['id']}"
    r = client.patch(path, json={'name': 'Ravi K', 'phone': '98450 12345', 'credit_limit': 2500})
    assert r.status_code == 200
    assert r.json() == {'id': ravi['id'], 'name': 'Ravi K', 'balance': 0, 'credit_limit': 2500, 'phone': '98450 12345'}
    assert client.patch(path, json={'credit_limit': 0}).json()['credit_limit'] == 0
    assert client.patch(path, json={}).status_code == 409
    assert client.patch(path, json={'balance': 0}).status_code == 422
    assert client.patch(path, json={'name': None}).status_code in (409, 422)
    assert client.patch(path, json={'phone': 'call me'}).status_code == 409
    assert client.patch(path, json={'credit_limit': '5'}).status_code == 422
    assert client.patch(f'/api/customers/{uuid.uuid4()}', json={'credit_limit': 1}).status_code == 409
    store.add_customer('Asha')
    taken = client.patch(path, json={'name': 'asha'})
    assert taken.status_code == 409 and 'already exists' in taken.json()['detail']

    sell(store, rice, 1000, store.read('customers', ravi['id']), cash=0)
    refused = client.delete(path)
    assert refused.status_code == 409
    assert refused.json()['detail'] == 'Collect or clear the ₹60.00 balance before deleting'
    security.role = 'operator'
    assert client.patch(path, json={'credit_limit': 1}).status_code == 403
    assert client.delete(path).status_code == 403
    security.role = 'owner'
    store.movement('repayment', ravi['id'], 6000, str(uuid.uuid4()), True)
    assert client.delete(path).json() == {'deleted': ravi['id']}
    assert client.get(f'{path}/ledger').status_code == 409
    assert client.delete(path).status_code == 409
    # Activity still lists the old sale with the name it was recorded with.
    state = client.get('/api/state').json()
    assert state['sales'][0]['sale']['customer'] == 'Ravi K'
    assert [c['name'] for c in state['customers']] == ['Asha']


def test_http_customer_writes_need_same_origin(http):
    client, _, (store, _, ravi) = http
    evil = {'Origin': 'https://evil.example'}
    assert client.patch(f"/api/customers/{ravi['id']}", json={'credit_limit': 1}, headers=evil).status_code == 403
    assert client.delete(f"/api/customers/{ravi['id']}", headers=evil).status_code == 403
    assert store.read('customers', ravi['id'])['credit_limit'] == 100000
