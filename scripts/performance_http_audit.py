"""No-provider loopback HTTP load test on disposable SQLite, one Uvicorn worker."""
import asyncio
from contextlib import closing
import json
import math
import os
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


async def load(client, name, path, body, workers, count):
    gate = asyncio.Semaphore(workers)
    async def one():
        async with gate:
            start = time.perf_counter()
            try:
                response = await client.request('POST' if body else 'GET', path, json=body)
                data = response.json()
                elapsed = (time.perf_counter() - start) * 1000
                ok = response.status_code == 200 and isinstance(data, dict)
                if body:
                    ok = ok and data.get('draft') is None and data.get('workflow', {}).get('model_calls') == 0
                return elapsed, ok, str(response.status_code)
            except Exception as exc:
                return (time.perf_counter() - start) * 1000, False, type(exc).__name__
    start = time.perf_counter()
    results = await asyncio.gather(*(one() for _ in range(count)))
    duration = time.perf_counter() - start
    good = [elapsed for elapsed, ok, _ in results if ok]
    errors = {}
    for _, ok, code in results:
        if not ok:
            errors[code] = errors.get(code, 0) + 1
    return {'endpoint': name, 'concurrency': workers, 'attempted': count,
            'successful': len(good), 'errors': errors, 'elapsed_s': round(duration, 3),
            'successful_requests_per_s': round(len(good) / duration, 2),
            'p50_ms': pct(good, .50), 'p95_ms': pct(good, .95), 'p99_ms': pct(good, .99),
            'all_attempts_p95_ms': pct([r[0] for r in results], .95)}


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
        before = store.snapshot()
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
                        await load(client, name, path, body, 1, 5)
                        for workers in (1, 5, 10, 25, 50):
                            row = await load(client, name, path, body, workers, 100)
                            rows.append(row)
                            print('HTTP_LOAD ' + json.dumps(row), flush=True)
                    after = store.snapshot()
                    # Read-only operations may write bounded workflow telemetry, but not financial records.
                    keys = ('products', 'customers', 'sales', 'movements')
                    stable = all(key in before and key in after and before[key] == after[key] for key in keys)
                    report = {'products': 1000, 'customers': 1000, 'server_workers': 1,
                              'mode': 'loopback-http-sqlite-no-model', 'rows': rows,
                              'financial_records_unchanged': stable}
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
