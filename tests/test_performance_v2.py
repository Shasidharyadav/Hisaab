"""Verify indexed history and exact, coherent local summaries."""
from contextlib import closing
import json
import sqlite3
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
    for invalid in (1.5, True, None):
        with pytest.raises(sqlite3.IntegrityError, match='Invalid stored sale amounts'):
            with closing(store.connect()) as c, c:
                c.execute('INSERT INTO sale VALUES(?,?,?)', (str(uuid.uuid4()),
                          json.dumps({'sale': {'total': invalid, 'cash': invalid, 'credit': 0}}), 1))
    assert store.summary()['sale_count'] == 0


def test_transactional_totals_rebuild_and_rollback(tmp_path):
    from app.local_totals import history_totals
    path = tmp_path / 'legacy-totals.sqlite3'
    store = Store(path)
    p = store.add_product('Rice', 'unit', 199, 10, 0)
    customer = store.add_customer('Buyer', 10000)
    d = store.prepare({'customer_id': customer['id'], 'cash_paise': 0,
                       'items': [{'product_id': p['id'], 'quantity': 2}]})
    store.commit(d['draft_id'], True, d['confirmation_token'])
    store.movement('repayment', customer['id'], 100, str(uuid.uuid4()), True)
    expected = store.summary(include_low_stock=False)
    with closing(store.connect()) as c, c:
        for row in c.execute("SELECT name FROM sqlite_master WHERE name LIKE 'hisaab_totals_v1_%'").fetchall():
            c.execute(f'DROP TRIGGER {row[0]}')
        c.execute('DROP TABLE local_history_totals_v1')
    reopened = Store(path)
    assert reopened.summary(include_low_stock=False) == expected
    with closing(reopened.connect()) as c:
        assert all(expected[k] == v for k, v in history_totals(c).items())
        c.execute('BEGIN IMMEDIATE')
        c.execute('DELETE FROM sale')
        c.execute('DELETE FROM movement')
        c.rollback()
    assert reopened.summary(include_low_stock=False) == expected
    with closing(reopened.connect()) as c, c:
        c.execute('UPDATE sale SET payload=payload')
        c.execute('UPDATE movement SET payload=payload')
    assert reopened.summary(include_low_stock=False) == expected
    assert Store(path).summary(include_low_stock=False) == expected


def test_exact_aggregate_math_beyond_sqlite_integer_range():
    from app.local_totals import add_int
    assert add_int('9223372036854775807', 1, 1) == '9223372036854775808'
    assert add_int('9223372036854775808', 1, -1) == '9223372036854775807'
