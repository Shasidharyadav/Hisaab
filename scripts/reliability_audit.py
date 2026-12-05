"""Bounded loopback reliability audit. Never accepts a remote target or cloud credentials."""
import argparse
import asyncio
from collections import Counter
from contextlib import asynccontextmanager, closing
import gzip
import json
import math
import statistics
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from app.core import Store


def percentile(values, q=.95):
    return round(sorted(values)[math.ceil(len(values)*q)-1], 3) if values else None


def rss_kib(pid):
    try:
        line = next(x for x in Path(f'/proc/{pid}/status').read_text().splitlines() if x.startswith('VmRSS:'))
        return int(line.split()[1])
    except (OSError, StopIteration, ValueError):
        return None


def seed(path, count=1000):
    store = Store(path)
    with closing(store.connect()) as c, c:
        c.executemany('INSERT INTO product VALUES(?,?,?,?,?,?,?)', (
            (f'00000000-0000-4000-8000-{i:012d}', f'QA Product {i:06d}', 'unit', 199, 10000, 0, 1)
            for i in range(1, count+1)))
        c.executemany('INSERT INTO customer VALUES(?,?,?,?)', (
            (f'10000000-0000-4000-8000-{i:012d}', f'QA Customer {i:06d}', 0, 10000)
            for i in range(1, count+1)))
    return store


@asynccontextmanager
async def server(path, *, admission=None):
    # Mirror the production worker settings when requested, but bind only loopback.
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    env = dict(os.environ)
    for key in list(env):
        if key.startswith(('GOOGLE_', 'GEMINI_', 'FIREBASE_', 'HISAAB_RUNTIME_')) or key in (
                'K_SERVICE', 'FIRESTORE_EMULATOR_HOST', 'FIREBASE_AUTH_EMULATOR_HOST'):
            env.pop(key, None)
    env.update(HISAAB_MODE='local', HISAAB_DB=str(path), HISAAB_LOCAL_ORIGIN=url,
               GOOGLE_GENAI_USE_VERTEXAI='false', GOOGLE_GENAI_USE_ENTERPRISE='false')
    argv = [sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1',
            '--port', str(port), '--workers', '1', '--no-access-log',
            '--ws-max-size', '65536', '--timeout-keep-alive', '5']
    if admission:
        argv.extend(['--limit-concurrency', str(admission)])
    start = time.perf_counter()
    p = subprocess.Popen(argv, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        async with httpx.AsyncClient(base_url=url, timeout=1, trust_env=False) as client:
            for _ in range(150):
                if p.poll() is not None:
                    raise RuntimeError('Local gateway exited during startup.')
                try:
                    if (await client.get('/healthz')).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(.1)
            else:
                raise RuntimeError('Gateway readiness timeout.')
        yield url, p, round((time.perf_counter()-start)*1000, 2)
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=5)


def client(url, cap):
    return httpx.AsyncClient(base_url=url, headers={'Origin': url},
                             limits=httpx.Limits(max_connections=cap, max_keepalive_connections=0),
                             timeout=30, trust_env=False)


async def batch(url, count, cap, state, totals, *, allow_overload=False):
    gate = asyncio.Semaphore(cap)
    scheduled = time.perf_counter()
    async with client(url, cap) as c:
        async def request(i):
            queued = time.perf_counter()
            async with gate:
                start = time.perf_counter()
                kind = 'state' if i % 5 == 0 else 'summary'
                target = '/api/state' if kind == 'state' else '/api/summary?include_low_stock=false'
                expected = state if kind == 'state' else totals
                try:
                    response = await c.get(target)
                    status = str(response.status_code)
                    valid = response.status_code == 200 and response.json() == expected
                    if response.status_code == 200 and not valid:
                        status = 'invalid_content'
                    return kind, status, valid, (start-queued)*1000, (time.perf_counter()-start)*1000, (time.perf_counter()-scheduled)*1000
                except (httpx.HTTPError, ValueError) as exc:
                    return kind, type(exc).__name__, False, (start-queued)*1000, (time.perf_counter()-start)*1000, (time.perf_counter()-scheduled)*1000
        rows = await asyncio.gather(*(request(i) for i in range(count)))
    statuses = dict(Counter(r[1] for r in rows))
    successful = [r for r in rows if r[2]]
    elapsed = time.perf_counter()-scheduled
    result = {'logical_clients': count, 'max_in_flight': cap, 'statuses': statuses,
              'successful': len(successful), 'elapsed_s': round(elapsed,3),
              'success_ops_s': round(len(successful)/elapsed,2),
              'queue_p95_ms': percentile([r[3] for r in rows]),
              'successful_service_p95_ms': percentile([r[4] for r in successful]),
              'all_attempts_end_to_end_p95_ms': percentile([r[5] for r in rows])}
    for kind in ('state','summary'):
        result[kind+'_service_p95_ms'] = percentile([r[4] for r in successful if r[0] == kind])
    if allow_overload:
        result['passed'] = set(statuses) <= {'200', '503'}
    else:
        result['passed'] = len(successful) == count
    return result


def emit(label, row):
    print(label+' '+json.dumps(row, sort_keys=True), flush=True)


async def capacity(path, max_clients):
    store = seed(path)
    state, totals = store.snapshot(), store.summary(include_low_stock=False)
    raw = json.dumps(state, ensure_ascii=False, separators=(',', ':')).encode()
    compression = {'raw_bytes':len(raw)}
    for level in (1, 6):
        start = time.perf_counter()
        packed = gzip.compress(raw, compresslevel=level, mtime=0)
        compression[f'gzip_{level}_encode_ms'] = round((time.perf_counter()-start)*1000,3)
        compression[f'gzip_{level}_bytes'] = len(packed)
        assert gzip.decompress(packed) == raw
    emit('PAYLOAD_EXPERIMENT', compression)
    reports = []
    async with server(path) as (url,p,cold):
        for n in (1, 25, 50, 100, 250, 500, 1000):
            if n > max_clients:
                continue
            report = await batch(url, n, min(n,128), state, totals)
            report.update(profile='unrestricted-loopback', rss_kib=rss_kib(p.pid))
            reports.append(report)
            emit('CAPACITY',report)
        # Recovery after a spike, without any artificial concurrency rejection.
        recovery = await batch(url, 5, 5, state, totals)
        recovery.update(profile='post-spike-recovery')
        reports.append(recovery)
        emit('CAPACITY',recovery)
    async with server(path, admission=40) as (url,p,_):
        for n in (25,100,500):
            if n > max_clients:
                continue
            report = await batch(url,n,min(n,128),state,totals,allow_overload=True)
            report.update(profile='configured-admission-40',rss_kib=rss_kib(p.pid))
            reports.append(report)
            emit('CAPACITY',report)
        recovery = await batch(url,5,5,state,totals)
        recovery.update(profile='admission-recovery')
        reports.append(recovery)
        emit('CAPACITY',recovery)
    unchanged = store.snapshot()==state and store.summary(include_low_stock=False)==totals
    return {'cold_start_ms':cold,'compression_experiment':compression,'rows':reports,
            'financial_records_unchanged':unchanged,
            'passed':unchanged and all(r['passed'] for r in reports)}


async def soak(path, duration):
    store=seed(path)
    state, totals=store.snapshot(),store.summary(include_low_stock=False)
    observations=[]
    async with server(path) as (url,p,cold):
        started=time.monotonic()
        first=rss_kib(p.pid)
        attempts=successes=0
        passed=True
        # Store only minute/batch aggregates, not every response or customer record.
        peak=first
        while time.monotonic()-started < duration:
            report=await batch(url,16,16,state,totals)
            attempts+=16
            successes+=report['successful']
            passed=passed and report['passed']
            rss=rss_kib(p.pid)
            if rss is not None:
                peak=max(peak or 0,rss)
            if not observations or time.monotonic()-started-observations[-1]['seconds']>=15:
                observations.append({'seconds':round(time.monotonic()-started,2),
                                     'rss_kib':rss,'batch_p95_ms':report['all_attempts_end_to_end_p95_ms'],
                                     'requests':attempts})
        elapsed=round(time.monotonic()-started,2)
        last=rss_kib(p.pid)
    unchanged=store.snapshot()==state and store.summary(include_low_stock=False)==totals
    warm=[x for x in observations if x['seconds']>=60 and x['rss_kib'] is not None]
    window=max(1,len(warm)//5)
    first_window=statistics.median(x['rss_kib'] for x in warm[:window]) if warm else None
    last_window=statistics.median(x['rss_kib'] for x in warm[-window:]) if warm else None
    out={'warm_window_first_median_kib':first_window,'warm_window_last_median_kib':last_window,
         'warm_median_change_kib':last_window-first_window if warm else None,
         'warm_samples':len(warm),'elapsed_s':elapsed,'requests':attempts,'successful':successes,'rss_initial_kib':first,
         'rss_final_kib':last,'rss_peak_kib':peak,'samples':observations,'financial_records_unchanged':unchanged,
         'passed':passed and unchanged}
    emit('SOAK', {k:v for k,v in out.items() if k!='samples'})
    return out


async def chaos(path):
    store=seed(path, 10)
    pid='00000000-0000-4000-8000-000000000001'
    async with server(path) as (url,p,cold):
        async with client(url,4) as c:
            r=await c.post('/api/drafts',json={'items':[{'product_id':pid,'quantity':1}]})
            assert r.status_code==200
            draft=r.json()
            route='/api/drafts/'+draft['draft_id']+'/commit'
            payload={'approved':True,'confirmation_token':draft['confirmation_token']}
            assert (await c.post(route,json={**payload,'approved':False})).status_code==409
            # Simulate lost receipt at the client after a confirmed commit.
            response=await c.post(route,json=payload)
            assert response.status_code==200
            # Don't depend on this response after restart.
        p.kill()
        p.wait(timeout=5)
    async with server(path) as (url,p,restart):
        async with client(url,4) as c:
            assert (await c.post(route,json={**payload,'confirmation_token':'wrong'})).status_code==409
            first=await c.post(route,json=payload)
            second=await c.post(route,json=payload)
            assert first.status_code==second.status_code==200 and first.json()==second.json()
            assert first.json()['transaction_id']==draft['draft_id']
            assert (await c.get('/healthz')).status_code==200
            assert (await c.get('/api/state',headers={'Host':'evil.example'})).status_code==403
    totals=store.summary(include_low_stock=False)
    assert totals['sale_count']==1 and totals['total_sales']==199 and store.read('products',pid)['stock']==9999
    out={'cold_start_ms':cold,'restart_ms':restart,'unique_sales':1,'receipt_replays':2,
         'wrong_token_rejected':True,'invalid_origin_rejected':True,'passed':True}
    emit('CHAOS',out)
    return out


async def run(args):
    with tempfile.TemporaryDirectory(prefix='hisaab-reliability-') as directory:
        path=Path(directory)/'disposable.sqlite3'
        if args.profile=='capacity':
            return await capacity(path,args.max_clients)
        if args.profile=='soak':
            return await soak(path,args.soak_seconds)
        return await chaos(path)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--profile',choices=('capacity','soak','chaos'),required=True)
    p.add_argument('--max-clients',type=int,choices=(100,250,500,1000),default=500)
    p.add_argument('--soak-seconds',type=int,default=45)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if not 10<=args.soak_seconds<=21600:
        p.error('Soak length must be 10–21600 seconds.')
    result=asyncio.run(run(args))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(result,indent=2))
    return 0 if result['passed'] else 1


if __name__=='__main__':
    raise SystemExit(main())
