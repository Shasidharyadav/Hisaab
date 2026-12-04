"""Run the same financial invariant checks against SQLite and disposable Firestore."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
import uuid

import pytest

from app.core import Conflict, Store


@pytest.fixture(params=['sqlite', 'firestore'])
def store(request, tmp_path):
    if request.param == 'sqlite':
        yield Store(tmp_path / 'invariants.sqlite3')
        return
    if not os.environ.get('FIRESTORE_EMULATOR_HOST'):
        pytest.skip('Firestore emulator not configured')
    from google.cloud import firestore
    from app.firestore_store import FirestoreStore

    db = firestore.Client(project='hisaab-test')
    try:
        yield FirestoreStore(db, str(uuid.uuid4()), 'invariants-owner')
    finally:
        db.close()


def sale(store, product, quantity, **fields):
    return store.prepare({'items': [{'product_id': product['id'], 'quantity': quantity}], **fields})


def commit(store, draft):
    return store.commit(draft['draft_id'], True, draft['confirmation_token'])


def test_uuid_aliases_are_aggregated_before_stock_validation(store):
    product = store.add_product('Oil', 'ml', 1251, 1000, 100)
    items = [
        {'product_id': product['id'], 'quantity': 500},
        {'product_id': product['id'].upper(), 'quantity': 500},
    ]
    draft = store.prepare({'items': items})
    assert len(draft['preview']['items']) == 1
    assert draft['preview']['total'] == 1251

    items[0]['quantity'] += 1
    insufficient = store.prepare({'items': items})
    with pytest.raises(Conflict, match='Insufficient stock'):
        commit(store, insufficient)
    assert store.snapshot()['products'][0]['stock'] == 1000

    result = commit(store, draft)
    assert result == commit(store, draft)
    assert store.summary()['total_sales'] == 1251
    assert store.snapshot()['products'][0]['stock'] == 0


def test_stock_returning_to_previous_value_does_not_unstale_approval(store):
    product = store.add_product('Rice', 'g', 1299, 7000, 100)
    old_sale = sale(store, product, 4000)
    old_restock = store.prepare_action('restock', product['id'], 1000)

    commit(store, sale(store, product, 500))
    store.movement('restock', product['id'], 500, str(uuid.uuid4()), True)
    with pytest.raises(Conflict, match='[Ss]tate changed'):
        commit(store, old_sale)
    with pytest.raises(Conflict, match='State changed'):
        store.commit_action(old_restock['draft_id'], True, old_restock['confirmation_token'])

    assert store.snapshot()['products'][0]['stock'] == 7000
    assert store.summary()['sale_count'] == 1
    assert store.summary()['total_sales'] == 650  # Per-line half-up rounding.


def test_balance_returning_to_previous_value_does_not_unstale_approval(store):
    customer = store.add_customer('Buyer', 10000)
    rice = store.add_product('Rice', 'unit', 101, 15, 0)
    oil = store.add_product('Oil', 'unit', 303, 15, 0)
    credit = {'customer_id': customer['id'], 'cash_paise': 0}
    commit(store, sale(store, rice, 1, **credit))
    old_sale = sale(store, rice, 1, **credit)
    old_repayment = store.prepare_action('repayment', customer['id'], 101)

    commit(store, sale(store, oil, 1, **credit))
    store.movement('repayment', customer['id'], 303, str(uuid.uuid4()), True)
    with pytest.raises(Conflict, match='[Ss]tate changed'):
        commit(store, old_sale)
    with pytest.raises(Conflict, match='State changed'):
        store.commit_action(old_repayment['draft_id'], True, old_repayment['confirmation_token'])

    assert store.summary()['outstanding'] == 101
    assert store.summary()['repayments'] == 303


def test_concurrent_retries_and_competing_drafts(store):
    product = store.add_product('Rice', 'unit', 199, 1, 0)
    draft = sale(store, product, 1)
    competing = sale(store, product, 1)

    def attempt(proposal):
        try:
            return commit(store, proposal)
        except Conflict:
            return None

    with ThreadPoolExecutor(max_workers=3) as pool:
        first, retry, rival = pool.map(attempt, [draft, draft, competing])
    if rival is None:
        assert first is not None and first == retry
    else:
        assert first is None and retry is None
    assert store.summary()['sale_count'] == 1
    assert store.snapshot()['products'][0]['stock'] == 0


def test_legacy_pending_rejected_but_committed_receipt_can_replay(store):
    product = store.add_product('Rice', 'unit', 199, 15, 0)
    completed = sale(store, product, 1)
    result = commit(store, completed)
    pending = sale(store, product, 1)
    if isinstance(store, Store):
        with closing(store.connect()) as conn, conn:
            conn.execute('DELETE FROM draft_versions WHERE id=?', (pending['draft_id'],))
    else:
        from google.cloud.firestore import DELETE_FIELD

        for draft in (completed, pending):
            store.ref('drafts', draft['draft_id']).update({'versions': DELETE_FIELD})
    with pytest.raises(Conflict, match='prepare again|new draft'):
        commit(store, pending)
    assert commit(store, completed) == result
    assert store.summary()['sale_count'] == 1
