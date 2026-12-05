"""Verify indexed history and exact, coherent local summaries."""
from contextlib import closing
import json
import uuid

import pytest

from app.core import Store


def test_history_indexes_migrate_existing_database(tmp_path):
    path = tmp_path / 'legacy.sqlite3'
    store = Store(path)
    product = store.add_product('Rice', 'unit', 199, 10, 0)
    draft = store.prepare({'items': [{'product_id': product['id'], 'quantity': 1}]})
    receipt = store.commit(draft['draft_id'], True, draft['confirmation_token'])
    movement = store.movement('restock', product['id'], 2, str(uuid.uuid4()), True)
    with closing(store.connect()) as c, c:
        c.execute('DROP INDEX sale_created')
        c.execute('DROP INDEX movement_created')
    reopened = Store(path)
    assert reopened.recent('sales') == [receipt]
    assert reopened.recent('movements') == [movement]
    assert reopened.snapshot()['sales'] == [receipt]
    with closing(reopened.connect()) as c:
        for table, index in [('sale', 'sale_created'), ('movement', 'movement_created')]:
            plan = c.execute(f'EXPLAIN QUERY PLAN SELECT payload FROM {table} ORDER BY created DESC LIMIT 100').fetchall()
            assert any(index in row['detail'] for row in plan)


def test_summary_exact_after_mixed_financial_operations(tmp_path):
    store = Store(tmp_path / 'money.sqlite3')
    p = store.add_product('Rice', 'unit', 199, 10, 9)
    customer = store.add_customer('Buyer', 10_000)
    assert store.summary(include_low_stock=False) == {
        'sale_count': 0, 'total_sales': 0, 'cash_sales': 0, 'credit_sales': 0,
        'repayments': 0, 'outstanding': 0,
    }
    d = store.prepare({'customer_id': customer['id'], 'cash_paise': 100,
                       'items': [{'product_id': p['id'], 'quantity': 2}]})
    receipt = store.commit(d['draft_id'], True, d['confirmation_token'])
    assert store.commit(d['draft_id'], True, d['confirmation_token']) == receipt
    store.movement('repayment', customer['id'], 98, str(uuid.uuid4()), True)
    store.movement('restock', p['id'], 1, str(uuid.uuid4()), True)
    expected = {'sale_count': 1, 'total_sales': 398, 'cash_sales': 100, 'credit_sales': 298,
                'repayments': 98, 'outstanding': 200}
    assert store.summary(include_low_stock=False) == expected
    assert store.summary() == {**expected, 'low_stock': [store.read('products', p['id'])]}


def test_summary_refuses_noninteger_historical_amount(tmp_path):
    store = Store(tmp_path / 'invalid.sqlite3')
    with closing(store.connect()) as c, c:
        c.execute('INSERT INTO sale VALUES(?,?,?)', (str(uuid.uuid4()),
                  json.dumps({'sale': {'total': 1.5, 'cash': 1.5, 'credit': 0}}), 1))
    with pytest.raises(ValueError, match='Invalid stored sale amounts'):
        store.summary()
