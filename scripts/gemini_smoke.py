"""Opt-in, bounded Gemini Developer API or Vertex smoke with disposable data."""
import asyncio
import contextlib
import json
import logging
import os
from pathlib import Path
import subprocess
import statistics
import tempfile
import time

def smoke_configuration():
    """Fail closed before provider calls; only run against disposable local stores."""
    from hisaab_agent.provider import api_key, provider

    expected = os.getenv("HISAAB_SMOKE_PROVIDER", "developer")
    if expected not in ("developer", "vertex"):
        return None
    if (os.getenv("HISAAB_MODE", "local") != "local" or os.getenv("K_SERVICE")
            or os.getenv("HISAAB_RUNTIME_RESOURCE") or provider() != expected):
        return None
    if expected == "vertex":
        if api_key() or not all(os.getenv(name, "").strip() for name in (
            "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION",
            "GEMINI_PLANNER_MODEL", "GEMINI_LIVE_MODEL",
        )):
            return None
    return expected


def check(condition, code):
    if not condition:
        raise AssertionError(code)


async def basic(expected='developer'):
    from hisaab_agent.provider import create_client, planner_model, provider
    check(provider() == expected, 'wrong_provider')
    client = create_client()
    try:
        result = await client.aio.models.generate_content(
            model=planner_model() if expected == 'vertex' else 'gemini-flash-latest',
            contents='Reply with a single word: OK.',
        )
        check(bool(result.text), 'empty_text')
    finally:
        await client.aio.aclose()
        client.close()


async def typed(store):
    from hisaab_agent.agent import run_command
    before = store.snapshot()
    result = await run_command(
        store, 'Prepare a bill for QA Buyer for 2 kg of Rice, with 100 rupees cash and the remainder on credit.'
    )
    draft = result.get('draft')
    check(draft is not None, 'missing_reviewable_draft')
    preview = draft['preview']
    check(preview['total'] == 12000 and preview['cash'] == 10000 and preview['credit'] == 2000, 'wrong_bill')
    check(result['workflow']['model_calls'] > 0, 'no_model_call')
    check(any(step['tool'] == 'prepare_sale_by_name' and step['status'] == 'ok'
              for step in result['workflow']['steps']), 'missing_tool_call')
    check(store.snapshot() == before, 'unexpected_business_mutation')


class SyntheticSocket:
    def __init__(self, pcm):
        self.pcm = pcm
        self.ready = asyncio.Event()
        self.finished = asyncio.Event()
        self.turn_complete = False
        self.audio_bytes = 0
        self.offset = 0
        self.sent_end = False
        self.error = False
        self.started = time.monotonic()
        self.marks = {}
        self.metrics = {}
        self.draft = None

    async def accept(self):
        pass

    async def send_json(self, value):
        kind = value.get('type')
        if kind in ('ready', 'input_transcription', 'output_transcription', 'workflow_progress', 'draft_preview', 'draft', 'turn_complete', 'error'):
            self.marks.setdefault(kind, round((time.monotonic() - self.started) * 1000))
        if kind == 'turn_complete':
            raw = value.get('metric', {})
            for key in ('server_end_to_first_audio_ms', 'server_end_to_first_tool_ms', 'server_tool_work_ms', 'server_end_to_preview_ms', 'server_end_to_draft_ms'):
                if isinstance(raw.get(key), (int, float)):
                    self.metrics[key] = raw[key]
        if kind == 'draft':
            self.draft = value.get('data')
        if kind == 'ready':
            self.ready.set()
        elif kind == 'turn_complete':
            self.turn_complete = True
            self.finished.set()
        elif kind == 'error':
            self.error = True
            self.finished.set()

    async def send_bytes(self, data):
        self.marks.setdefault('first_audio', round((time.monotonic() - self.started) * 1000))
        self.audio_bytes += len(data)

    async def close(self, code=1000):
        self.finished.set()

    async def receive(self):
        await self.ready.wait()
        if self.offset < len(self.pcm):
            chunk = self.pcm[self.offset:self.offset + 3200]
            self.offset += len(chunk)
            await asyncio.sleep(0.10)
            return {'type': 'websocket.receive', 'bytes': chunk}
        if not self.sent_end:
            self.sent_end = True
            self.marks['input_end'] = round((time.monotonic() - self.started) * 1000)
            return {'type': 'websocket.receive', 'text': json.dumps({'type': 'end_audio'})}
        await self.finished.wait()
        return {'type': 'websocket.disconnect'}


async def voice(store, root, sale=False, diagnostics=None):
    from app.live import bridge
    wav = str(root / 'synthetic.wav')
    subprocess.run(['espeak-ng', '-v', 'en', '-s', '145', '-w', wav,
                    ('Prepare a bill for QA Buyer for two kilograms of rice, one hundred rupees cash and the rest on credit.' if sale else 'How much rice is in stock?')], check=True, timeout=10,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pcm = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', wav,
                                   '-f', 's16le', '-ac', '1', '-ar', '16000', '-'],
                                  timeout=10, stderr=subprocess.DEVNULL)
    before = store.snapshot()
    ws = SyntheticSocket(pcm)
    try:
        await bridge(ws, store)
    finally:
        if diagnostics is not None:
            diagnostics.update({'stages_ms': ws.marks, 'provider_metrics_ms': ws.metrics, 'audio_bytes': ws.audio_bytes, 'input_duration_ms': round(len(pcm) / 32)})
    check(ws.ready.is_set(), 'live_handshake_failed')
    check(not ws.error, 'live_provider_error')
    check(ws.turn_complete and ws.audio_bytes > 0, 'no_complete_audio_turn')
    if sale:
        check(ws.draft is not None, 'missing_reviewable_draft')
        preview = ws.draft['preview']
        check(preview['total'] == 12000 and preview['cash'] == 10000 and preview['credit'] == 2000, 'wrong_bill')
    check(store.snapshot() == before, 'unexpected_business_mutation')


async def execute(name, fn, samples=None, diagnostics=None):
    start = time.monotonic()
    try:
        # SDK exceptions may contain request information. Emit only controlled fields.
        with open(os.devnull, 'w') as sink:
            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                await asyncio.wait_for(fn(), timeout=70)
        elapsed = round((time.monotonic() - start) * 1000)
        if samples is not None:
            samples.append(elapsed)
        print(f'{name}: PASS ({elapsed / 1000:.3f}s)', flush=True)
        if diagnostics is not None:
            print('VOICE_PHASES ' + json.dumps(diagnostics, sort_keys=True), flush=True)
        return True
    except Exception as exc:
        allowed = {'wrong_provider', 'empty_text', 'missing_reviewable_draft',
                   'wrong_bill', 'no_model_call', 'missing_tool_call',
                   'unexpected_business_mutation', 'live_handshake_failed',
                   'live_provider_error', 'no_complete_audio_turn'}
        # Never print exception messages, URLs, responses or tracebacks.
        reason = str(exc) if isinstance(exc, AssertionError) and str(exc) in allowed else type(exc).__name__
        code = getattr(exc, 'code', None)
        status = f' HTTP {code}' if isinstance(code, int) and 400 <= code <= 599 else ''
        print(f'{name}: FAIL ({reason}{status}) after {time.monotonic() - start:.3f}s', flush=True)
        if diagnostics is not None:
            print('VOICE_PHASES ' + json.dumps(diagnostics, sort_keys=True), flush=True)
        return False


async def main():
    logging.disable(logging.CRITICAL)
    expected = smoke_configuration()
    if expected is None:
        print('Invalid or incomplete smoke configuration; no requests sent.', flush=True)
        return 1
    from app.core import Store
    with tempfile.TemporaryDirectory(prefix='hisaab-smoke-') as tmp:
        root = Path(tmp)
        def shop(name):
            store = Store(root / name)
            store.add_product('Rice', 'g', 6000, 5000, 1000)
            store.add_customer('QA Buyer', 100000)
            return store
        def summary(label, values, attempts):
            print('LATENCY_SUMMARY ' + json.dumps({
                'operation': label, 'attempts': attempts, 'successes': len(values),
                'samples_ms': values,
                'min_ms': min(values) if values else None,
                'median_ms': statistics.median(values) if values else None,
                'max_ms': max(values) if values else None,
            }), flush=True)
        if expected == 'vertex':
            # Single bounded attempt per stage; stop on failure to limit paid calls.
            stages = [
                ('Vertex text API', lambda: basic('vertex')),
                ('Vertex ADK sale draft', lambda: typed(shop('typed.sqlite3'))),
                ('Vertex Live stock query', lambda: voice(shop('voice.sqlite3'), root)),
                ('Vertex Live sale draft', lambda: voice(shop('voice-sale.sqlite3'), root, sale=True)),
            ]
            for label, run in stages:
                if not await execute(label, run):
                    return 1
            return 0
        if os.getenv('HISAAB_VOICE_RECHECK') == '1':
            read_diag = {}
            live_ok = await execute('Gemini Live stock query manual endpointing', lambda: voice(shop('voice.sqlite3'), root, diagnostics=read_diag), diagnostics=read_diag)
            if not live_ok:
                return 1
            sale_diag = {}
            sale_ok = await execute('Gemini Live sale draft manual endpointing', lambda: voice(shop('voice-sale.sqlite3'), root, sale=True, diagnostics=sale_diag), diagnostics=sale_diag)
            return 0 if sale_ok else 1
        text_times = []
        if not await execute('Gemini text API #1', basic, text_times):
            summary('text_api', text_times, 1)
            return 1
        for index in (2, 3):
            await execute(f'Gemini text API #{index}', basic, text_times)
        summary('text_api', text_times, 3)
        typed_times = []
        for index in range(1, 4):
            await execute(f'ADK sale draft #{index}', lambda: typed(shop(f'typed-{index}.sqlite3')), typed_times)
        summary('typed_sale', typed_times, 3)
        read_diag = {}
        live_ok = await execute('Gemini Live stock query', lambda: voice(shop('voice.sqlite3'), root, diagnostics=read_diag), diagnostics=read_diag)
        sale_ok = False
        if live_ok:
            sale_diag = {}
            sale_ok = await execute('Gemini Live sale draft', lambda: voice(shop('voice-sale.sqlite3'), root, sale=True, diagnostics=sale_diag), diagnostics=sale_diag)
        else:
            print('Voice sale skipped after failed stock query; no further voice quota consumed.', flush=True)
        return 0 if len(text_times) == len(typed_times) == 3 and live_ok and sale_ok else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
