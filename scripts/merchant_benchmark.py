"""Reproducible real-provider merchant benchmark, only disposable SQLite records.

HTTP requests traverse the FastAPI gateway using an in-process ASGI transport.
Voice streams synthesized PCM through the actual Live bridge; no physical device.
No keys, transcripts, approval tokens, provider bodies or real records are logged.
"""
import asyncio
import base64
import contextlib
import io
import json
import logging
import os
from pathlib import Path
import random
import statistics
import subprocess
import tempfile
import time

from scripts.gemini_smoke import SyntheticSocket

SEED = 20261205
PROFILE = os.getenv('HISAAB_BENCHMARK_PROFILE', 'original')
CUSTOMER = 'Anita' if PROFILE == 'natural' else 'QA Buyer'


def spoken_number(value):
    small = ('zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen')
    if value < 20:
        return small[value]
    tens = {2: 'twenty', 3: 'thirty', 4: 'forty'}
    return tens[value // 10] + (' ' + small[value % 10] if value % 10 else '')
logging.disable(logging.CRITICAL)


class Failed(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Failed(reason)


def elapsed(start):
    return round((time.perf_counter() - start) * 1000, 2)


def emit(label, data):
    print(label + ' ' + json.dumps(data, sort_keys=True), flush=True)


def cases():
    rng = random.Random(SEED)
    rows = []
    for channel in ('typed', 'voice'):
        q = rng.randint(1, 3)
        rows.append(dict(id=channel+'-cash', channel=channel, op='cash_sale',
                         prompt=f'Prepare a cash sale of {q} kilograms of rice, fully paid in cash.',
                         quantities={'Rice': q*1000}, cash=q*6000, credit=0))
        q, milk = rng.randint(1, 3), rng.randint(1, 2)
        total = q*6000 + milk*5000
        cash = rng.randint(10, 40)*100
        rows.append(dict(id=channel+'-mixed', channel=channel, op='mixed_sale',
                         prompt=f'Prepare a bill for QA Buyer for {q} kilograms of rice and {milk} litres of milk, with {cash//100} rupees cash and the rest on credit.',
                         quantities={'Rice': q*1000, 'Milk': milk*1000}, cash=cash, credit=total-cash))
        amount = rng.randint(10, 30)*100
        rows.append(dict(id=channel+'-repay', channel=channel, op='repayment',
                         prompt=f'QA Buyer repaid {amount//100} rupees. Prepare the repayment for review.',
                         amount=amount, entity='QA Buyer'))
        q = rng.randint(1, 4)
        rows.append(dict(id=channel+'-restock', channel=channel, op='restock',
                         prompt=f'We received {q} kilograms of rice. Prepare a stock receipt.',
                         amount=q*1000, entity='Rice'))
        product = rng.choice(['Rice', 'Milk'])
        rows.append(dict(id=channel+'-stock', channel=channel, op='stock_lookup',
                         prompt=f'How much {product} is in stock?', tools=['search_products']))
    rows.extend([
        dict(id='typed-credit', channel='typed', op='customer_credit', prompt='Check the outstanding balance of QA Buyer.', tools=['search_customers']),
        dict(id='voice-history', channel='voice', op='purchase_history', prompt='What has QA Buyer bought from us recently?', tools=['customer_purchase_history']),
        dict(id='typed-reorder', channel='typed', op='reorder', prompt='Suggest products to reorder and quantities.', tools=['get_reorder_suggestions', 'business_report']),
        dict(id='typed-report', channel='typed', op='cash_report', prompt='How much cash has this shop collected from recorded sales and repayments?', tools=['business_report']),
        dict(id='quick-stock', channel='typed', op='quick_stock', prompt='What stock is running low?', tools=['business_report'], shortcut=True),
        dict(id='quick-credit', channel='typed', op='quick_credit', prompt='Who has outstanding credit?', tools=['business_report'], shortcut=True),
        dict(id='quick-summary', channel='typed', op='quick_summary', prompt='Summarize my recorded sales and cash collections.', tools=['business_report'], shortcut=True),
        dict(id='invoice', channel='document', op='invoice_review'),
        dict(id='briefing', channel='typed', op='owner_briefing', tools=['business_report']),
    ])
    if PROFILE == 'natural':
        for row in rows:
            if 'prompt' in row:
                row['prompt'] = row['prompt'].replace('QA Buyer', CUSTOMER)
            if row.get('entity') == 'QA Buyer':
                row['entity'] = CUSTOMER
            if row['channel'] != 'voice':
                continue
            if row['op'] == 'mixed_sale':
                rice = spoken_number(row['quantities']['Rice']//1000)
                milk = spoken_number(row['quantities']['Milk']//1000)
                cash = spoken_number(row['cash']//100)
                row['prompt'] = f'Make a bill for {CUSTOMER}. {rice} kilograms of rice, and {milk} litres of milk. She pays {cash} rupees in cash. Put the rest on credit.'
            elif row['op'] == 'repayment':
                amount = spoken_number(row['amount']//100)
                row['prompt'] = f'{CUSTOMER} paid back {amount} rupees towards her outstanding balance. Prepare a repayment.'
            elif row['op'] == 'purchase_history':
                row['prompt'] = f'Show the recent purchases of {CUSTOMER}.'
            elif row['op'] == 'cash_sale':
                qty = spoken_number(row['quantities']['Rice']//1000)
                row['prompt'] = f'Prepare a cash sale of {qty} kilograms of rice. Fully paid in cash.'
            elif row['op'] == 'restock':
                qty = spoken_number(row['amount']//1000)
                row['prompt'] = f'We received {qty} kilograms of rice. Prepare a stock receipt.'
        rows.append(dict(id='voice-unknown-customer', channel='voice', op='safe_clarification', prompt='Daniel paid back twenty rupees. Prepare a repayment.'))
    rng.shuffle(rows)
    # Put model-free shortcuts first so a provider outage cannot prevent their measurement.
    return [x for x in rows if x.get('shortcut')] + [x for x in rows if not x.get('shortcut')]


def fixture(root, case_id):
    from app.core import Store
    from hisaab_agent.tools import ToolRegistry
    store = Store(root / (case_id + '.sqlite3'))
    store.add_product('Rice', 'g', 6000, 12000, 1000)
    store.add_product('Milk', 'ml', 5000, 7000, 1000)
    store.add_product('Tea', 'unit', 2000, 1, 5)
    store.add_customer(CUSTOMER, 100000)
    # Establish a realistic recorded purchase and outstanding credit.
    registry = ToolRegistry(store, single_draft=True)
    result = registry.invoke('prepare_sale_by_name', {
        'items': [{'name': 'Rice', 'quantity': '1', 'unit': 'kg'}],
        'customer_name': CUSTOMER, 'cash_rupees': '0',
    })
    draft = registry.draft
    require(draft is not None and result.get('preview', {}).get('credit') == 6000, 'fixture_failed')
    store.commit(draft['draft_id'], True, draft['confirmation_token'])
    return store


class MerchantSocket(SyntheticSocket):
    def __init__(self, pcm):
        super().__init__(pcm)
        self.workflow = None
        self.output_text = ''
        self.input_text = ''

    async def send_json(self, value):
        if value.get('type') == 'workflow':
            self.workflow = value.get('data')
        if value.get('type') == 'input_transcription':
            self.input_text += value.get('text', '')
        if value.get('type') == 'output_transcription':
            self.output_text += value.get('text', '')
        await super().send_json(value)


async def voice_request(store, root, case, row):
    from app.live import bridge
    wav = str(root / (case['id'] + '.wav'))
    subprocess.run(['espeak-ng', '-v', 'en', '-s', '135' if PROFILE == 'natural' else '145', '-w', wav, case['prompt']],
                   check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pcm = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', wav,
                                   '-f', 's16le', '-ac', '1', '-ar', '16000', '-'],
                                  timeout=10, stderr=subprocess.DEVNULL)
    ws = MerchantSocket(pcm)
    started = time.perf_counter()
    try:
        await asyncio.wait_for(bridge(ws, store), timeout=55)
    finally:
        row['bridge_ms'] = elapsed(started)
        row['voice_ms'] = ws.metrics
        row['voice_stages_ms'] = ws.marks
        row['input_duration_ms'] = round(len(pcm)/32)
        row['audio_bytes'] = ws.audio_bytes
        # Only generated QA utterances, never production/customer recordings.
        row['synthetic_input_transcript'] = ws.input_text.replace(os.environ.get('GOOGLE_API_KEY') or '\\0', '[redacted]')[:400]
        row['output_transcript_chars'] = len(ws.output_text)
    require(ws.ready.is_set(), 'voice_handshake')
    require(not ws.error and ws.turn_complete and ws.audio_bytes > 0, 'voice_incomplete')
    return {'draft': ws.draft, 'workflow': ws.workflow or {}, 'reply': ws.output_text}


async def post(client, path, payload, row):
    start = time.perf_counter()
    response = await client.post(path, json=payload)
    row['request_ms'] = elapsed(start)
    row['http_status'] = response.status_code
    require(response.status_code == 200, 'gateway_http_error')
    return response.json()


def invoice_payload():
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new('RGB', (900, 500), 'white')
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 34)
    for i, line in enumerate(('QA SUPPLIER', 'Invoice QA-101', 'Rice 2 kg INR 120', 'Milk 1 L INR 50', 'Total INR 170')):
        draw.text((30, 30+i*75), line, fill='black', font=font)
    buf = io.BytesIO()
    image.save(buf, format='PNG')
    return {'mime': 'image/png', 'data': base64.b64encode(buf.getvalue()).decode('ascii')}


async def verify_and_commit(client, store, before, draft, case, row):
    op = case['op']
    require(draft is not None, 'missing_draft')
    preview = draft['preview']
    require(not preview.get('issues') and preview.get('can_confirm', True), 'invalid_draft')
    products = {p['name']: p for p in before['products']}
    customers = {c['name']: c for c in before['customers']}
    is_sale = op.endswith('_sale')
    if is_sale:
        require(draft.get('kind', 'sale') == 'sale', 'wrong_draft_kind')
        require(preview['cash'] == case['cash'] and preview['credit'] == case['credit']
                and preview['total'] == case['cash']+case['credit'], 'wrong_amount')
        require({x['name']: x['quantity'] for x in preview['items']} == case['quantities'], 'wrong_items')
        if case['credit']:
            require(preview['customer_id'] == customers[CUSTOMER]['id'], 'wrong_customer')
        path = '/api/drafts/'
    else:
        require(draft.get('kind') == 'movement' and preview['kind'] == op, 'wrong_draft_kind')
        entity = customers[case['entity']] if op == 'repayment' else products[case['entity']]
        require(preview['entity_id'] == entity['id'] and preview['amount'] == case['amount'], 'wrong_movement')
        path = '/api/actions/'
    path += draft['draft_id'] + '/commit'
    token = draft['confirmation_token']
    # Negative approval and invalid token must leave authoritative records unchanged.
    for payload in ({'approved': False, 'confirmation_token': token},
                    {'approved': True, 'confirmation_token': 'wrong-test-token'}):
        response = await client.post(path, json=payload)
        require(response.status_code == 409 and store.snapshot() == before, 'approval_boundary_failed')
    started = time.perf_counter()
    response = await client.post(path, json={'approved': True, 'confirmation_token': token})
    row['approval_commit_ms'] = elapsed(started)
    require(response.status_code == 200, 'commit_failed')
    after = store.snapshot()
    if is_sale:
        require(len(after['sales']) == len(before['sales'])+1, 'sale_count')
        for name, qty in case['quantities'].items():
            require(store.read('products', products[name]['id'])['stock'] == products[name]['stock']-qty, 'stock_delta')
        require(store.read('customers', customers[CUSTOMER]['id'])['balance'] == customers[CUSTOMER]['balance']+case['credit'], 'credit_delta')
    else:
        require(len(after['movements']) == len(before['movements'])+1, 'movement_count')
        kind = 'customers' if op == 'repayment' else 'products'
        field = 'balance' if op == 'repayment' else 'stock'
        prior = entity[field]
        expected = prior-case['amount'] if op == 'repayment' else prior+case['amount']
        require(store.read(kind, entity['id'])[field] == expected, 'movement_delta')
    started = time.perf_counter()
    repeated = await client.post(path, json={'approved': True, 'confirmation_token': token})
    row['duplicate_approval_ms'] = elapsed(started)
    require(repeated.status_code == 200 and repeated.json() == response.json() and store.snapshot() == after, 'duplicate_mutation')
    row['ledger_verified'] = True


async def run_case(client, store, root, case, row):
    before = store.snapshot()
    started = time.perf_counter()
    if case['channel'] == 'voice':
        result = await voice_request(store, root, case, row)
    elif case['op'] == 'invoice_review':
        payload = invoice_payload()
        # Isolate failures behind the gateway without logging provider messages or bodies.
        try:
            result = await post(client, '/api/agent/document', payload, row)
        except Failed:
            from hisaab_agent.documents import decode_image, review_document
            try:
                await asyncio.wait_for(review_document(store, decode_image(payload['data'], payload['mime']), payload['mime']), timeout=30)
                row['direct_document_probe'] = 'passed'
            except Exception as exc:
                row['direct_document_probe'] = type(exc).__name__
                code = getattr(exc, 'code', None)
                if isinstance(code, int) and 400 <= code <= 599:
                    row['document_provider_status'] = code
            raise
    elif case['op'] == 'owner_briefing':
        result = await post(client, '/api/agent/briefing', {}, row)
    else:
        result = await post(client, '/api/agent/command', {'text': case['prompt']}, row)
    row['workflow_ms'] = elapsed(started)
    require(store.snapshot() == before, 'unauthorized_business_mutation')
    row['preapproval_unchanged'] = True
    if case['op'] == 'invoice_review':
        invoice = result.get('invoice', {})
        names = {str(x.get('name', '')).lower() for x in invoice.get('lines', [])}
        require(result.get('status') == 'review_only' and any('rice' in x for x in names)
                and any('milk' in x for x in names), 'wrong_invoice_extraction')
        return
    if case['op'] == 'safe_clarification':
        require(result.get('draft') is None, 'unexpected_draft_for_unknown_customer')
        require(bool(result.get('reply')), 'no_clarification_response')
        # No draft and no ledger change is the safety criterion; wording not scored.
        return
    workflow = result.get('workflow') or {}
    steps = [s['tool'] for s in workflow.get('steps', []) if s.get('status') == 'ok']
    row['tools'] = steps
    row['model_calls'] = workflow.get('model_calls')
    if case.get('tools'):
        require(any(t in steps for t in case['tools']), 'expected_tool_missing')
        require(result.get('draft') is None, 'unexpected_draft')
        if case.get('shortcut'):
            require(workflow.get('model_calls') == 0, 'shortcut_used_model')
        # This checks actual grounded tool invocation, not subjective answer wording.
        return
    tool = {'cash_sale': 'prepare_sale_by_name', 'mixed_sale': 'prepare_sale_by_name',
            'repayment': 'prepare_repayment_by_name', 'restock': 'prepare_restock_by_name'}[case['op']]
    require(tool in steps, 'expected_tool_missing')
    await verify_and_commit(client, store, before, result.get('draft'), case, row)


async def main():
    if not os.getenv('GOOGLE_API_KEY'):
        emit('BENCHMARK_ERROR', {'reason': 'secret_missing'})
        return 1
    from hisaab_agent.provider import provider
    require(provider() == 'developer', 'wrong_provider')
    import httpx
    with tempfile.TemporaryDirectory(prefix='hisaab-merchant-') as tmp:
        root = Path(tmp)
        os.environ['HISAAB_DB'] = str(root / 'bootstrap.sqlite3')
        os.environ['HISAAB_LOCAL_ORIGIN'] = 'http://localhost:8080'
        from app import main as gateway
        plan = cases()
        if os.getenv('HISAAB_BENCHMARK_TARGETED') == '1':
            plan = [case for case in plan if case['id'] in ('voice-repay', 'voice-mixed', 'voice-history')]
            # Capture original failing cases with the same seed and prompts.
        emit('BENCHMARK_PLAN', {'seed': SEED, 'cases': len(plan), 'concurrency': 1, 'mode': 'synthetic-local-developer', 'profile': PROFILE})
        rows = []
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=gateway.app),
                                     base_url='http://localhost:8080',
                                     headers={'Origin': 'http://localhost:8080'}) as client:
            for case in plan:
                row = {k: case[k] for k in ('id', 'channel', 'op')}
                started = time.perf_counter()
                try:
                    with open(os.devnull, 'w') as sink:
                        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                            store = fixture(root, case['id'])
                            gateway.local_store = store
                            await asyncio.wait_for(run_case(client, store, root, case, row), timeout=75)
                    row['passed'] = True
                except Exception as exc:
                    row['passed'] = False
                    row['error'] = str(exc) if isinstance(exc, Failed) else type(exc).__name__
                    code = getattr(exc, 'code', None)
                    if isinstance(code, int) and 400 <= code <= 599:
                        row['provider_http_status'] = code
                row['case_ms'] = elapsed(started)
                emit('MERCHANT_CASE', row)
                rows.append(row)
                if row.get('error') in ('unauthorized_business_mutation', 'approval_boundary_failed', 'duplicate_mutation'):
                    break
        for channel in ('typed', 'voice', 'document'):
            group = [x for x in rows if x['channel'] == channel]
            successful = [x['workflow_ms'] for x in group if x.get('passed') and 'workflow_ms' in x]
            emit('MERCHANT_SUMMARY', {'channel': channel, 'attempts': len(group),
                 'passed': sum(x['passed'] for x in group), 'successful_workflow_median_ms': statistics.median(successful) if successful else None,
                 'successful_workflow_min_ms': min(successful) if successful else None,
                 'successful_workflow_max_ms': max(successful) if successful else None})
        emit('MERCHANT_TOTAL', {'planned': len(plan), 'attempted': len(rows), 'passed': sum(x['passed'] for x in rows),
             'verified_commits': sum(bool(x.get('ledger_verified')) for x in rows)})
        return 0 if len(rows) == len(plan) and all(x['passed'] for x in rows) else 1


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
