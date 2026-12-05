"""One-off phase probes. Fixed synthetic inputs; no raw response/credential logs."""
import asyncio
import contextlib
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

logging.disable(logging.CRITICAL)
PROMPT = 'Reply with the word OK only.'
ALIAS = 'gemini-flash-latest'


def ms(start):
    return round((time.monotonic() - start) * 1000)


def report(row):
    print('PHASE_DIAGNOSTIC ' + json.dumps(row, sort_keys=True), flush=True)


def error_info(exc):
    row = {'error_type': type(exc).__name__}
    for name in ('code', 'status_code'):
        value = getattr(exc, name, None)
        if isinstance(value, int) and 400 <= value <= 599:
            row['http_status'] = value
            break
    received = getattr(exc, 'rcvd', None)
    if received is not None and isinstance(getattr(received, 'code', None), int):
        row['websocket_close_code'] = int(received.code)
    return row


def rest(model, key, path):
    # Header provided through stdin, not command-line arguments or logs.
    fmt = ('{"http_status":%{http_code},"dns_s":%{time_namelookup},'
           '"connect_s":%{time_connect},"tls_s":%{time_appconnect},'
           '"ttfb_s":%{time_starttransfer},"total_s":%{time_total}}')
    row = {'probe': 'raw_rest', 'model': model, 'automatic_retries': False}
    try:
        proc = subprocess.run(
            ['curl', '--disable', '--config', '-', '--silent', '--output', os.devnull,
             '--connect-timeout', '8', '--max-time', '30', '--retry', '0',
             '--write-out', fmt, '--data-binary', '@' + str(path),
             'https://generativelanguage.googleapis.com/v1beta/models/' + model + ':generateContent'],
            input='header = "x-goog-api-key: ' + key + '"\nheader = "Content-Type: application/json"\n',
            text=True, capture_output=True, timeout=35)
        raw = json.loads(proc.stdout)
        row.update({'curl_exit': proc.returncode, 'http_status': raw['http_status']})
        for key_name in ('dns_s', 'connect_s', 'tls_s', 'ttfb_s', 'total_s'):
            row[key_name.replace('_s', '_ms')] = round(raw[key_name] * 1000)
    except Exception as exc:
        row.update(error_info(exc))
    report(row)
    return row.get('http_status')


async def sdk(key):
    from google import genai
    from google.genai import types
    rows = []
    start = time.monotonic()
    client = None
    try:
        client = genai.Client(vertexai=False, api_key=key,
            http_options=types.HttpOptions(timeout=25000,
                retry_options=types.HttpRetryOptions(attempts=1)))
        rows.append({'probe': 'sdk_init', 'elapsed_ms': ms(start)})
        for index in (1, 2):
            start = time.monotonic()
            row = {'probe': 'sdk_request', 'model': ALIAS, 'index': index,
                   'reused_client': index > 1, 'automatic_retries': False}
            try:
                result = await asyncio.wait_for(client.aio.models.generate_content(
                    model=ALIAS, contents=PROMPT), timeout=30)
                row['success'] = bool(result.text)
            except Exception as exc:
                row.update(error_info(exc))
                row['success'] = False
            row['elapsed_ms'] = ms(start)
            rows.append(row)
            if row.get('http_status') in (401, 403, 429):
                break
    except Exception as exc:
        rows.append({'probe': 'sdk_init', **error_info(exc)})
    finally:
        if client is not None:
            start = time.monotonic()
            try:
                await asyncio.wait_for(client.aio.aclose(), timeout=5)
                client.close()
                rows.append({'probe': 'sdk_cleanup', 'elapsed_ms': ms(start)})
            except Exception as exc:
                rows.append({'probe': 'sdk_cleanup', **error_info(exc)})
    return rows


async def direct_live(key):
    from google import genai
    from hisaab_agent.provider import live_model
    row = {'probe': 'direct_live', 'model': live_model(),
           'input': 'text', 'tools': False, 'audio_bytes': 0}
    start = time.monotonic()
    client = None
    async def session_test():
        nonlocal client
        client = genai.Client(vertexai=False, api_key=key)
        async with client.aio.live.connect(model=live_model(),
                config={'response_modalities': ['AUDIO']}) as session:
            row['handshake_ms'] = ms(start)
            send = time.monotonic()
            await session.send_realtime_input(text=PROMPT)
            row['send_ms'] = ms(send)
            async for message in session.receive():
                if message.data:
                    row.setdefault('first_audio_after_send_ms', ms(send))
                    row['audio_bytes'] += len(message.data)
                if message.server_content and message.server_content.turn_complete:
                    row['turn_complete_after_send_ms'] = ms(send)
                    break
    try:
        await asyncio.wait_for(session_test(), timeout=35)
        row['success'] = row['audio_bytes'] > 0 and 'turn_complete_after_send_ms' in row
    except Exception as exc:
        row.update(error_info(exc))
        row['success'] = False
    finally:
        row['elapsed_ms'] = ms(start)
        if client is not None:
            try:
                await asyncio.wait_for(client.aio.aclose(), timeout=5)
                client.close()
            except Exception:
                row['cleanup_failed'] = True
    return row


async def main():
    from hisaab_agent.provider import planner_model
    key = os.getenv('GOOGLE_API_KEY', '')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', key):
        report({'probe': 'secret', 'success': False})
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'request.json'
        path.write_text(json.dumps({'contents': [{'parts': [{'text': PROMPT}]}]}))
        status = rest(ALIAS, key, path)
        if status in (401, 403, 429):
            report({'probe': 'remaining_probes', 'skipped': 'auth_or_quota'})
            return 1
        status = rest(planner_model(), key, path)
        if status in (401, 403, 429):
            report({'probe': 'remaining_probes', 'skipped': 'auth_or_quota'})
            return 1
    # Suppress SDK output; only emit fixed numeric diagnostics.
    with open(os.devnull, 'w') as sink:
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            rows = await sdk(key)
            if not any(r.get('http_status') in (401, 403, 429) for r in rows):
                rows.append(await direct_live(key))
    for row in rows:
        report(row)
    return 0 if all(row.get('success', True) for row in rows) else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
