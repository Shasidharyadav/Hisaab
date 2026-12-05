"""Opt-in, bounded real Developer API smoke; never print credentials or model outputs."""
import asyncio
import contextlib
import json
import logging
import os
from pathlib import Path
import subprocess
import tempfile
import time

logging.disable(logging.CRITICAL)


def check(condition, code):
    if not condition:
        raise AssertionError(code)


async def basic():
    from hisaab_agent.provider import create_client, provider
    check(provider() == 'developer', 'wrong_provider')
    client = create_client()
    try:
        result = await client.aio.models.generate_content(
            model='gemini-flash-latest',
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

    async def accept(self):
        pass

    async def send_json(self, value):
        kind = value.get('type')
        if kind == 'ready':
            self.ready.set()
        elif kind == 'turn_complete':
            self.turn_complete = True
            self.finished.set()
        elif kind == 'error':
            self.error = True
            self.finished.set()

    async def send_bytes(self, data):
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
            return {'type': 'websocket.receive', 'text': json.dumps({'type': 'end_audio'})}
        await self.finished.wait()
        return {'type': 'websocket.disconnect'}


async def voice(store, root):
    from app.live import bridge
    wav = str(root / 'synthetic.wav')
    subprocess.run(['espeak-ng', '-v', 'en', '-s', '145', '-w', wav,
                    'How much rice is in stock?'], check=True, timeout=10,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pcm = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', wav,
                                   '-f', 's16le', '-ac', '1', '-ar', '16000', '-'],
                                  timeout=10, stderr=subprocess.DEVNULL)
    before = store.snapshot()
    ws = SyntheticSocket(pcm)
    await bridge(ws, store)
    check(ws.ready.is_set(), 'live_handshake_failed')
    check(not ws.error, 'live_provider_error')
    check(ws.turn_complete and ws.audio_bytes > 0, 'no_complete_audio_turn')
    check(store.snapshot() == before, 'unexpected_business_mutation')


async def execute(name, fn):
    start = time.monotonic()
    try:
        # SDK exceptions may contain request information. Emit only controlled fields.
        with open(os.devnull, 'w') as sink:
            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                await asyncio.wait_for(fn(), timeout=70)
        print(f'{name}: PASS ({time.monotonic() - start:.1f}s)', flush=True)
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
        print(f'{name}: FAIL ({reason}{status})', flush=True)
        return False


async def main():
    if not os.getenv('GOOGLE_API_KEY'):
        print('Secret missing; no requests sent.', flush=True)
        return 1
    from app.core import Store
    with tempfile.TemporaryDirectory(prefix='hisaab-smoke-') as tmp:
        root = Path(tmp)
        def shop(name):
            store = Store(root / name)
            store.add_product('Rice', 'g', 6000, 5000, 1000)
            store.add_customer('QA Buyer', 100000)
            return store
        auth = await execute('Gemini text API', basic)
        if not auth:
            return 1
        typed_ok = await execute('ADK sale draft and approval boundary', lambda: typed(shop('typed.sqlite3')))
        live_ok = await execute('Gemini Live synthetic speech through app bridge', lambda: voice(shop('voice.sqlite3'), root))
        return 0 if typed_ok and live_ok else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
