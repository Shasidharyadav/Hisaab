"""Regression coverage for local dashboard admission and approved receipt replays."""
import asyncio
from contextlib import closing
import json
import threading
import time

import pytest

from app.core import Conflict, Store


def test_receipt_replay_needs_no_writer_reservation(tmp_path, monkeypatch):
    store = Store(tmp_path / 'replay.sqlite3')
    p = store.add_product('Rice', 'unit', 199, 1, 0)
    d = store.prepare({'items': [{'product_id': p['id'], 'quantity': 1}]})
    receipt = store.commit(d['draft_id'], True, d['confirmation_token'])
    original_connect = store.connect
    statements = []

    def traced_connect():
        c = original_connect()
        c.set_trace_callback(statements.append)
        return c

    monkeypatch.setattr(store, 'connect', traced_connect)
    # A reserved writer lock permits readers but blocks a second BEGIN IMMEDIATE.
    with closing(original_connect()) as writer:
        writer.execute('BEGIN IMMEDIATE')
        assert store.commit(d['draft_id'], True, d['confirmation_token']) == receipt
        with pytest.raises(Conflict, match='Invalid confirmation'):
            store.commit(d['draft_id'], True, 'wrong-token')
        with pytest.raises(Conflict, match='Explicit confirmation'):
            store.commit(d['draft_id'], False, d['confirmation_token'])
    assert not any('BEGIN IMMEDIATE' in sql.upper() for sql in statements)
    assert store.summary()['sale_count'] == 1
    assert store.read('products', p['id'])['stock'] == 0


def test_snapshot_stays_fresh_and_preserves_schema(tmp_path):
    store = Store(tmp_path / 'snapshot.sqlite3')
    p = store.add_product('Rice', 'unit', 199, 1, 0)
    before = store.snapshot()
    d = store.prepare({'items': [{'product_id': p['id'], 'quantity': 1}]})
    result = store.commit(d['draft_id'], True, d['confirmation_token'])
    after = store.snapshot()
    assert set(after) == {'products', 'customers', 'sales', 'events', 'movements'}
    assert before['products'][0]['stock'] == 1 and not before['sales']
    assert after['products'][0]['stock'] == 0
    assert after['sales'] == [result]
    assert after['events'] == result['events']


def test_local_dashboard_limits_worker_concurrency(tmp_path, monkeypatch):
    from app.main import state

    store = Store(tmp_path / 'dashboard.sqlite3')
    store.add_product('Rice', 'unit', 199, 1, 0)
    snapshot = store.snapshot
    lock = threading.Lock()
    active = peak = 0

    def measured_snapshot():
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            time.sleep(.02)
            return snapshot()
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(store, 'snapshot', measured_snapshot)

    async def scenario():
        responses = await asyncio.gather(*(state(store) for _ in range(12)))
        assert all(response.status_code == 200 for response in responses)
        assert all(json.loads(response.body) == snapshot() for response in responses)

    asyncio.run(scenario())
    asyncio.run(scenario())  # Limiter must not be bound to an earlier test loop.
    assert 1 <= peak <= 2
