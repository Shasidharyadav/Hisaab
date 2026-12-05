#!/usr/bin/env python3
"""Compare deterministic SQLite tool latency at two source revisions, without model calls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import logging
import math
from pathlib import Path
import platform
import sqlite3
import sys
import tempfile
import threading
import time


def benchmark(source, size, repeats, workers):
    sys.path.insert(0, str(source))
    from app.core import Store
    from hisaab_agent.tools import ToolRegistry

    logging.getLogger('hisaab.telemetry').setLevel(logging.WARNING)

    samples_for_thread = threading.local()

    class MeasuredStore(Store):
        def connect(self):
            connection = super().connect()
            if getattr(samples_for_thread, 'measuring', False):
                connection.set_trace_callback(self.statement)
            return connection

        @staticmethod
        def statement(sql):
            if sql.lstrip().upper().startswith('SELECT'):
                samples_for_thread.reads += 1

    def sample(store, tool, arguments):
        registry = ToolRegistry(store, channel='benchmark')
        samples_for_thread.reads = 0
        samples_for_thread.measuring = True
        start = time.perf_counter_ns()
        try:
            result = registry.invoke(tool, arguments)
            elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
            if result.get('error'):
                raise RuntimeError(f'{tool} failed: {result["error"]}')
            return elapsed_ms, samples_for_thread.reads
        finally:
            samples_for_thread.measuring = False
            registry.discard_pending()

    def percentile(samples, quantile):
        return round(sorted(samples)[math.ceil(len(samples) * quantile) - 1], 3)

    with tempfile.TemporaryDirectory(prefix='hisaab-benchmark-') as directory:
        store = MeasuredStore(Path(directory) / 'isolated.sqlite3')
        with closing(store.connect()) as conn, conn:
            for i in range(1, size + 1):
                conn.execute('INSERT INTO product VALUES(?,?,?,?,?,?,?)', (
                    f'00000000-0000-4000-8000-{i:012d}', f'Product {i:04d}',
                    'g', 6000, 5_000_000, 1000, 1000,
                ))
                conn.execute('INSERT INTO customer VALUES(?,?,?,?)', (
                    f'10000000-0000-4000-8000-{i:012d}', f'Customer {i:04d}', 0, 100000,
                ))
        product_id = '00000000-0000-4000-8000-000000000001'
        customer_id = '10000000-0000-4000-8000-000000000001'
        sale = {'customer_id': customer_id, 'items': [{'product_id': product_id, 'quantity': 500}],
                'cash_paise': None}
        for _ in range(150):
            draft = store.prepare(sale)
            store.commit(draft['draft_id'], True, draft['confirmation_token'])
        workloads = [
            ('get_product', {'product_id': product_id}),
            ('search_products', {'query': 'Product 0001'}),
            ('search_customers', {'query': 'Customer 0001'}),
            ('get_customer_history', {'customer_id': customer_id}),
            ('get_summary', {}),
            ('review_invoice_lines', {'lines': [{'name': f'Product {i:04d}'} for i in range(1, 9)]}),
            ('prepare_sale', sale),
        ]
        report = {}
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for tool, arguments in workloads:
                for _ in range(5):
                    sample(store, tool, arguments)
                samples = list(pool.map(lambda _: sample(store, tool, arguments), range(repeats)))
                timings, reads = zip(*samples)
                report[tool] = {
                    'p50_ms': percentile(timings, .50), 'p95_ms': percentile(timings, .95),
                    'p99_ms': percentile(timings, .99), 'selects_per_call': sorted(set(reads)),
                }
    return {
        'environment': {'python': platform.python_version(), 'sqlite': sqlite3.sqlite_version,
                        'platform': platform.system(), 'machine': platform.machine()},
        'products': size, 'customers': size, 'sales': 150, 'samples_per_workload': repeats,
        'concurrency': workers, 'model_calls': 0, 'workloads': report,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path(__file__).resolve().parents[1],
                        help='Checkout from which to import Hisaab')
    parser.add_argument('--size', type=int, default=800)
    parser.add_argument('--repeats', type=int, default=60)
    parser.add_argument('--workers', type=int, default=1)
    args = parser.parse_args()
    if not 8 <= args.size <= 1000 or not 10 <= args.repeats <= 200:
        parser.error('Use 8–1,000 records per catalogue and 10–200 samples per workload.')
    if not 1 <= args.workers <= 8:
        parser.error('Use 1–8 workers.')
    print(json.dumps(benchmark(args.source.resolve(), args.size, args.repeats, args.workers), indent=2))


if __name__ == '__main__':
    main()
