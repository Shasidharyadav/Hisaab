"""No-provider loopback HTTP load test on disposable SQLite, one Uvicorn worker."""
import asyncio
from contextlib import closing
import json
import math
import os
import random
import platform
import sqlite3
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from app.core import Store


def pct(samples, p):
    return round(sorted(samples)[math.ceil(len(samples) * p) - 1], 3) if samples else None


async def load(client, name, path, body, workers, count, expected, round_index):
    gate = asyncio.Semaphore(workers)
    async def one():
        async with gate:
            start = time.perf_counter()
            try:
                response = await client.request('POST' if body else 'GET', path, json=body)
                wire_ms = (time.perf_counter() - start) * 1000
                data = response.json()
                elapsed = (time.perf_counter() - start) * 1000
                ok = response.status_code == 200 and isinstance(data, dict)
                if ok and name == 'summary':
                    ok = all(data.get(k) == v for k, v in expected['summary'].items())
                elif ok and name == 'state':
                    ok = data == expected['state']
                elif ok and body:
                    ok = (data.get('draft') is None and data.get('workflow', {}).get('model_calls') == 0
                          and data.get('reply') == 'No products are low on stock.')
                return elapsed, ok, 'invalid_response' if response.status_code == 200 and not ok else str(response.status_code), wire_ms, len(response.content)
            except Exception as exc:
                return (time.perf_counter() - start) * 1000, False, type(exc).__name__, None, 0
    start = time.perf_counter()
    results = await asyncio.gather(*(one() for _ in range(count)))
    duration = time.perf_counter() - start
    good = [row[0] for row in results if row[1]]
    wire = [row[3] for row in results if row[1]]
    errors = {}
    for _, ok, code, _, _ in results:
        if not ok:
            errors[code] = errors.get(code, 0) + 1
    return {'endpoint': name, 'round': round_index, 'concurrency': workers, 'attempted': count,
            'successful': len(good), 'errors': errors, 'elapsed_s': round(duration, 3),
            'successful_requests_per_s': round(len(good) / duration, 2),
            'p50_ms': pct(good, .50), 'p95_ms': pct(good, .95), 'p99_ms': pct(good, .99),
            'all_attempts_p95_ms': pct([r[0] for r in results], .95),
            'wire_p95_ms': pct(wire, .95), 'response_bytes': sorted(set(r[4] for r in results if r[1])),
            'samples_ms': [round(r[0], 3) for r in results], 'success_flags': [r[1] for r in results]}


async def main():
    for name in ('GOOGLE_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_CLOUD_PROJECT',
                 'HISAAB_RUNTIME_RESOURCE', 'K_SERVICE'):
        os.environ.pop(name, None)
    os.environ['HISAAB_MODE'] = 'local'
    with tempfile.TemporaryDirectory(prefix='hisaab-http-load-') as tmp:
        db = Path(tmp) / 'test.sqlite3'
        store = Store(db)
        with closing(store.connect()) as conn, conn:
            for i in range(1, 1001):
                conn.execute('INSERT INTO product VALUES(?,?,?,?,?,?,?)', (
                    f'00000000-0000-4000-8000-{i:012d}', f'Product {i:04d}',
                    'g', 6000, 5000000, 1000, 1000))
                conn.execute('INSERT INTO customer VALUES(?,?,?,?)', (
                    f'10000000-0000-4000-8000-{i:012d}', f'Customer {i:04d}', 0, 100000))
        for _ in range(150):
            draft = store.prepare({'customer_id': '10000000-0000-4000-8000-000000000001',
                                   'items': [{'product_id': '00000000-0000-4000-8000-000000000001', 'quantity': 500}]})
            store.commit(draft['draft_id'], True, draft['confirmation_token'])
        before = store.snapshot()
        expected = {'state': before, 'summary': store.summary()}
        # Separate serial snapshot and JSON encode costs; not a concurrent profiler.
        phases = {'snapshot_ms': [], 'json_encode_ms': [], 'json_decode_ms': []}
        for _ in range(100):
            start = time.perf_counter(); snapshot = store.snapshot(); next_at = time.perf_counter()
            encoded = json.dumps(snapshot, ensure_ascii=False, separators=(',', ':')).encode(); encoded_at = time.perf_counter()
            assert json.loads(encoded) == snapshot
            phases['snapshot_ms'].append((next_at-start)*1000)
            phases['json_encode_ms'].append((encoded_at-next_at)*1000)
            phases['json_decode_ms'].append((time.perf_counter()-encoded_at)*1000)
        phase_report = {k: {'p50': pct(v, .5), 'p95': pct(v, .95), 'p99': pct(v, .99)} for k,v in phases.items()}
        print('SERIAL_PHASES ' + json.dumps(phase_report), flush=True)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        origin = f'http://127.0.0.1:{port}'
        env = dict(os.environ, HISAAB_DB=str(db), HISAAB_LOCAL_ORIGIN=origin)
        with open(Path(tmp) / 'server.log', 'w') as log:
            process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
                                        '--host', '127.0.0.1', '--port', str(port),
                                        '--workers', '1', '--no-access-log'],
                                       env=env, stdout=log, stderr=log)
            try:
                async with httpx.AsyncClient(base_url=origin, headers={'Origin': origin},
                                             limits=httpx.Limits(max_connections=50, max_keepalive_connections=50),
                                             timeout=15, trust_env=False) as client:
                    for _ in range(100):
                        if process.poll() is not None:
                            raise RuntimeError('server exited')
                        try:
                            if (await client.get('/healthz')).status_code == 200:
                                break
                        except httpx.HTTPError:
                            pass
                        await asyncio.sleep(.1)
                    else:
                        raise RuntimeError('server did not become ready')
                    workloads = [('summary', '/api/summary', None),
                                 ('state', '/api/state', None),
                                 ('model_free_stock', '/api/agent/command',
                                  {'text': 'What stock is running low?'})]
                    rows = []
                    for name, path, body in workloads:
                        await load(client, name, path, body, 1, 5, expected, 0)
                    rng = random.Random(20261205)
                    for round_index in range(1, 4):
                        schedule = [(name, path, body, workers) for name, path, body in workloads
                                    for workers in (1, 5, 10, 25, 50)]
                        rng.shuffle(schedule)
                        for name, path, body, workers in schedule:
                            row = await load(client, name, path, body, workers, 100, expected, round_index)
                            rows.append(row)
                            print('HTTP_LOAD ' + json.dumps({k:v for k,v in row.items() if k not in ('samples_ms','success_flags')}), flush=True)
                    after = store.snapshot()
                    # Read-only operations may write bounded workflow telemetry, but not financial records.
                    keys = ('products', 'customers', 'sales', 'movements', 'events')
                    stable = all(key in before and key in after and before[key] == after[key] for key in keys)
                    stable = stable and store.summary() == expected['summary']
                    report = {'products': 1000, 'customers': 1000, 'sales': 150, 'server_workers': 1,
                              'python': platform.python_version(), 'sqlite': sqlite3.sqlite_version,
                              'cpu_count': os.cpu_count(), 'platform': platform.platform(), 'seed': 20261205,
                              'mode': 'loopback-http-sqlite-no-model', 'rows': rows, 'serial_phases': phase_report,
                              'financial_records_unchanged': stable}
                    for name, _, _ in workloads:
                        for workers in (1, 5, 10, 25, 50):
                            group = [r for r in rows if r['endpoint']==name and r['concurrency']==workers]
                            samples = [v for r in group for v,ok in zip(r['samples_ms'],r['success_flags']) if ok]
                            print('HTTP_POOLED ' + json.dumps({'endpoint': name, 'concurrency': workers,
                                  'attempted': sum(r['attempted'] for r in group), 'successful': len(samples),
                                  'p50_ms': pct(samples,.5), 'p95_ms': pct(samples,.95), 'p99_ms': pct(samples,.99),
                                  'round_p95_ms': [r['p95_ms'] for r in group]}), flush=True)
                    print('HTTP_TOTAL ' + json.dumps({'requests': sum(r['attempted'] for r in rows),
                          'successful': sum(r['successful'] for r in rows), 'financial_records_unchanged': stable}))
                    Path('performance-results').mkdir(exist_ok=True)
                    Path('performance-results/http.json').write_text(json.dumps(report, indent=2))
                    return 0 if stable and all(r['attempted'] == r['successful'] for r in rows) else 1
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
