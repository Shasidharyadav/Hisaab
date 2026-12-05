#!/usr/bin/env python3
"""Matched SQLite scalability and mixed traffic audit; disposable data only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import logging
import math
import os
from pathlib import Path
import random
import sqlite3
import tempfile
import time

from app.core import Store

logging.disable(logging.INFO)


def measure(fn):
    start = time.perf_counter()
    fn()
    return (time.perf_counter() - start) * 1000


def metrics(samples, elapsed):
    ordered = sorted(samples)
    return {'samples': len(samples), 'p50_ms': round(ordered[math.ceil(len(samples)*.5)-1], 3),
            'p95_ms': round(ordered[math.ceil(len(samples)*.95)-1], 3),
            'p99_ms': round(ordered[math.ceil(len(samples)*.99)-1], 3),
            'elapsed_s': round(elapsed, 3), 'operations_per_s': round(len(samples)/elapsed, 2)}


def emit(rows, row):
    rows.append(row)
    print('V2_BENCH ' + json.dumps(row, sort_keys=True), flush=True)


def seeded_store(path, catalogue_size, sales, journal):
    store = Store(path)
    with closing(store.connect()) as c:
        actual = c.execute('PRAGMA journal_mode=' + journal).fetchone()[0]
        assert actual.lower() == journal.lower()
        with c:
            c.executemany('INSERT INTO product VALUES(?,?,?,?,?,?,?)', (
                (f'00000000-0000-4000-8000-{i:012d}', f'Product {i:06d}', 'unit', 199, 1_000_000, 0, 1)
                for i in range(1, catalogue_size+1)))
            c.executemany('INSERT INTO customer VALUES(?,?,?,?)', (
                (f'10000000-0000-4000-8000-{i:012d}', f'Customer {i:06d}', 0, 100_000)
                for i in range(1, catalogue_size+1)))
    # Use a genuine receipt shape, then bulk-insert deterministic synthetic historical
    # receipts for scalability. No claim that the synthetic rows represent real writes.
    pid = '00000000-0000-4000-8000-000000000001'
    d = store.prepare({'items': [{'product_id': pid, 'quantity': 1}]})
    receipt = store.commit(d['draft_id'], True, d['confirmation_token'])
    with closing(store.connect()) as c, c:
        c.execute('DELETE FROM sale')
        def records():
            for i in range(sales):
                ident = f'20000000-0000-4000-8000-{i:012d}'
                yield ident, json.dumps({**receipt, 'transaction_id': ident}), float(i)
        c.executemany('INSERT INTO sale VALUES(?,?,?)', records())
    return store, pid


def check_totals(store, expected):
    assert store.summary(include_low_stock=False) == {
        'sale_count': expected, 'total_sales': 199*expected, 'cash_sales': 199*expected,
        'credit_sales': 0, 'repayments': 0, 'outstanding': 0,
    }


def history(rows, root):
    for size in (1_000, 10_000, 100_000):
        store, _ = seeded_store(root / f'history-{size}.sqlite3', 1000, size, 'delete')
        check_totals(store, size)
        expected_recent = [f'20000000-0000-4000-8000-{i:012d}' for i in range(size-1, size-101, -1)]
        def recent():
            assert [x['transaction_id'] for x in store.recent('sales')] == expected_recent
        for name, fn in [('summary', lambda: check_totals(store, size)), ('recent_sales', recent)]:
            for _ in range(3):
                fn()
            start = time.perf_counter()
            samples = [measure(fn) for _ in range(20)]
            emit(rows, {'workload': name, 'sales': size, 'catalogue': 1000,
                        'journal': 'delete', **metrics(samples, time.perf_counter()-start)})
        check_totals(store, size)


def mixed(rows, root):
    # Each concurrency/journal trial has a fresh database and the same workload.
    # A sale operation includes prepare + approved commit + exact receipt replay.
    for journal in ('delete', 'wal'):
        for workers in (1, 10, 25, 50):
            store, _ = seeded_store(root / f'mixed-{journal}-{workers}.sqlite3', 1000, 1000, journal)
            jobs = ['sale']*60 + ['summary']*60 + ['snapshot']*30 + ['search']*50
            random.Random(20261205).shuffle(jobs)
            def run(job):
                i, kind = job
                def action():
                    if kind == 'sale':
                        # Unique product per operation: no expected stock conflicts.
                        pid = f'00000000-0000-4000-8000-{i+2:012d}'
                        draft = store.prepare({'items': [{'product_id': pid, 'quantity': 1}]})
                        receipt = store.commit(draft['draft_id'], True, draft['confirmation_token'])
                        assert receipt == store.commit(draft['draft_id'], True, draft['confirmation_token'])
                        assert receipt['sale']['total'] == 199
                    elif kind == 'summary':
                        summary = store.summary(include_low_stock=False)
                        assert summary['total_sales'] == summary['sale_count'] * 199
                        assert summary['cash_sales'] == summary['total_sales']
                        assert 1000 <= summary['sale_count'] <= 1060
                    elif kind == 'snapshot':
                        snapshot = store.snapshot()
                        assert len(snapshot['products']) == 1000 and len(snapshot['sales']) == 100
                        assert all(x['stock'] >= 0 for x in snapshot['products'])
                    else:
                        result = store.find_exact_name('products', f'product {i+2:06d}')
                        assert result and result['id'] == f'00000000-0000-4000-8000-{i+2:012d}'
                return kind, measure(action)
            start = time.perf_counter()
            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(run, enumerate(jobs)))
            elapsed = time.perf_counter()-start
            check_totals(store, 1060)
            for i, kind in enumerate(jobs):
                if kind == 'sale':
                    assert store.read('products', f'00000000-0000-4000-8000-{i+2:012d}')['stock'] == 999999
            emit(rows, {'workload': 'mixed_total', 'concurrency': workers, 'journal': journal,
                        'financial_invariants': True, **metrics([x[1] for x in results], elapsed)})
            for kind in sorted(set(jobs)):
                samples = [ms for name, ms in results if name == kind]
                # Do not report per-type throughput using total wall duration.
                report = metrics(samples, elapsed)
                report.pop('operations_per_s')
                emit(rows, {'workload': 'mixed_'+kind, 'concurrency': workers, 'journal': journal, **report})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workload', choices=('history', 'mixed'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    rows = []
    with tempfile.TemporaryDirectory(prefix='hisaab-v2-') as directory:
        (history if args.workload == 'history' else mixed)(rows, Path(directory))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({'sqlite': sqlite3.sqlite_version, 'rows': rows}, indent=2))


if __name__ == '__main__':
    main()
