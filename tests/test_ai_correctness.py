"""AI correctness (team feedback 2026-12-06): money the model sees, remembered references,
similar customer names and undo-by-request. Real SQLite storage; no real Gemini."""
import asyncio
import json

import pytest

from app.core import Store, rupees
from hisaab_agent.tools import ToolRegistry

MONEY_KEYS = {'balance', 'credit_limit', 'price', 'total', 'cash', 'credit', 'prior_balance', 'new_balance',
              'outstanding', 'total_sales', 'cash_sales', 'credit_sales', 'repayments', 'recorded_cash_inflow',
              'revenue', 'revenue_paise', 'headroom', 'credit_reversed'}


def walk(value):
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from walk(item)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item)


def ints(value):
    if isinstance(value, bool):
        return
    if isinstance(value, int):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from ints(item)
    elif isinstance(value, list):
        for item in value:
            yield from ints(item)


def assert_no_raw_money(result):
    for row in walk(result):
        for key, value in row.items():
            if key in MONEY_KEYS or key.endswith('_paise'):
                assert not isinstance(value, int) or isinstance(value, bool), (key, value, row)
        if row.get('kind') == 'repayment' or row.get('unit') == 'paise':
            for key in ('amount', 'prior_value', 'new_value'):
                assert not isinstance(row.get(key), int), (key, row)


@pytest.fixture
def shashi(tmp_path):
    """Shashi's repro: ₹10 per piece product, customer with an ₹8 credit limit."""
    store = Store(tmp_path / 'shashi.sqlite3')
    rice = store.add_product('QA Juniper Rice', 'unit', 1000, 5, 0)
    anu = store.add_customer('QA Juniper Anu East', 800)
    return store, rice, anu


SHASHI_SALE = {'items': [{'name': 'QA Juniper Rice', 'quantity': '1', 'unit': 'unit'}],
               'customer_name': 'QA Juniper Anu East', 'cash_rupees': '0'}


# ---------- A1: money reaches the model as rupee strings ----------

def test_shashi_credit_sale_model_sees_rupees_matching_review_card(shashi):
    store, _, _ = shashi
    registry = ToolRegistry(store, single_draft=True)
    seen = registry.invoke_for_model('prepare_sale_by_name', dict(SHASHI_SALE))
    text = json.dumps(seen, ensure_ascii=False)
    assert '₹10.00' in text and '₹8.00' in text
    assert 'Over credit limit by ₹2.00' in text
    assert 1000 not in set(ints(seen)) and 800 not in set(ints(seen))
    assert 'confirmation_token' not in text
    assert_no_raw_money(seen)
    # The review card formats the unchanged paise draft; chat must say the same amounts.
    card = registry.draft['preview']
    assert card['total'] == 1000 and card['credit_limit'] == 800
    assert seen['preview']['total'] == rupees(card['total']) == '₹10.00'
    assert seen['preview']['credit'] == rupees(card['credit'])
    assert seen['preview']['credit_limit'] == rupees(card['credit_limit']) == '₹8.00'
    assert seen['preview']['new_balance'] == rupees(card['new_balance'])
    line = seen['preview']['items'][0]
    assert line['amount'] == '₹10.00' and line['price'] == '₹10.00 per piece' and line['quantity'] == '1 pc'


def test_search_customers_balance_reaches_model_as_rupees(shashi):
    store, rice, _ = shashi
    ravi = store.add_customer('Ravi', 0)
    sale = store.prepare({'customer_id': ravi['id'], 'items': [{'product_id': rice['id'], 'quantity': 4}],
                          'cash_paise': 0})
    store.commit(sale['draft_id'], True, sale['confirmation_token'])
    assert store.read('customers', ravi['id'])['balance'] == 4000
    seen = ToolRegistry(store).invoke_for_model('search_customers', {'query': 'Ravi'})
    match = seen['matches'][0]
    assert match['balance'] == '₹40.00'
    assert match['credit_limit'] == 'no limit'
    assert 4000 not in set(ints(seen))


def test_every_report_and_preview_hides_raw_paise(shashi):
    store, rice, anu = shashi
    store.add_product('Sugar', 'g', 4500, 3000, 1000)
    sale = store.prepare({'customer_id': anu['id'], 'items': [{'product_id': rice['id'], 'quantity': 2}],
                          'cash_paise': 500})
    store.commit(sale['draft_id'], True, sale['confirmation_token'])
    registry = ToolRegistry(store, max_calls=40)
    for kind in ('summary', 'stock_summary', 'low_stock', 'recent_sales', 'credit', 'cash', 'top_products',
                 'movements', 'reorder_history', 'alerts'):
        seen = registry.invoke_for_model('business_report', {'kind': kind})
        assert 'error' not in seen, kind
        assert_no_raw_money(seen)
    summary = registry.invoke_for_model('business_report', {'kind': 'summary'})
    assert summary['total_sales'] == '₹20.00' and summary['outstanding'] == '₹15.00'
    top = registry.invoke_for_model('business_report', {'kind': 'top_products'})
    assert top['products'][0]['revenue'] == '₹20.00' and 'revenue_paise' not in top['products'][0]
    stock = registry.invoke_for_model('search_products', {'query': 'Sugar'})['matches'][0]
    assert stock['price'] == '₹45.00 per kg' and stock['quantity'] == '3 kg' and stock['threshold'] == '1 kg'
    history = registry.invoke_for_model('customer_purchase_history', {'customer_name': 'QA Juniper Anu East'})
    assert_no_raw_money(history)
    assert history['customer']['balance'] == '₹15.00'
    repayment = registry.invoke_for_model('prepare_repayment_by_name',
                                          {'customer_name': 'QA Juniper Anu East', 'amount_rupees': '5'})
    assert_no_raw_money(repayment)
    assert repayment['preview']['amount'] == '₹5.00' and repayment['preview']['new_value'] == '₹10.00'
    assert registry.draft['preview']['amount'] == 500
    restock = registry.invoke_for_model('prepare_restock_by_name',
                                        {'product_name': 'Sugar', 'quantity': '2', 'unit': 'kg'})
    assert restock['preview']['amount'] == '2 kg' and restock['preview']['new_value'] == '5 kg'
    assert registry.draft['preview']['amount'] == 2000


# ---------- a scripted ADK model (no network) for end-to-end run_command checks ----------

def scripted_model(steps):
    from google.adk.models.base_llm import BaseLlm
    from google.adk.models.llm_response import LlmResponse
    from google.genai import types

    class ScriptedModel(BaseLlm):
        model: str = 'scripted-test-model'
        steps: list = []
        requests: list = []

        async def generate_content_async(self, llm_request, stream=False):
            self.requests.append(llm_request)
            step = self.steps[len(self.requests) - 1]
            if isinstance(step, str):
                part = types.Part(text=step)
            else:
                part = types.Part(function_call=types.FunctionCall(name=step[0], args=step[1]))
            yield LlmResponse(content=types.Content(role='model', parts=[part]))

    return ScriptedModel(steps=list(steps), requests=[])


def run_scripted(monkeypatch, store, text, steps):
    from hisaab_agent import agent
    model = scripted_model(steps)
    monkeypatch.setattr(agent, 'configure_adk', lambda: 'developer')
    monkeypatch.setattr(agent, 'planner_model', lambda: model)
    return asyncio.run(agent.run_command(store, text)), model


def request_text(llm_request):
    """Everything the model was sent: prompt text and tool results."""
    chunks = []
    for content in llm_request.contents:
        for part in content.parts or []:
            if part.text:
                chunks.append(part.text)
            if part.function_response:
                chunks.append(json.dumps(part.function_response.response, ensure_ascii=False))
    return '\n'.join(chunks)


def test_adk_model_reads_rupees_and_ui_draft_stays_in_paise(shashi, monkeypatch):
    store, _, _ = shashi
    text = 'QA Juniper Anu East ke liye QA Juniper Rice ka 1 piece udhaar ka bill review ke liye banao.'
    result, model = run_scripted(monkeypatch, store, text, [('prepare_sale_by_name', SHASHI_SALE), 'Review the bill.'])
    seen = request_text(model.requests[1])
    assert '₹10.00' in seen and '₹8.00' in seen and 'Over credit limit by ₹2.00' in seen
    tool_result = next(part.function_response.response for content in model.requests[1].contents
                       for part in content.parts or [] if part.function_response)
    assert_no_raw_money(tool_result)
    assert 1000 not in set(ints(tool_result)) and 800 not in set(ints(tool_result))
    assert result['draft']['preview']['total'] == 1000 and result['draft']['confirmation_token']
    assert tool_result['preview']['total'] == rupees(result['draft']['preview']['total'])
    assert store.snapshot()['sales'] == []


def test_voice_tool_results_reach_model_as_rupees(shashi):
    from types import SimpleNamespace
    from app.live import LiveWorkflows

    class Socket:
        def __init__(self):
            self.messages = []

        async def send_json(self, data):
            self.messages.append(data)

    async def scenario():
        store, _, _ = shashi
        socket, delivered = Socket(), []

        async def respond(results):
            delivered.extend(results)

        workflow = LiveWorkflows(socket, store, respond)
        await workflow.start([SimpleNamespace(id='call-1', name='prepare_sale_by_name', args=dict(SHASHI_SALE))])
        await workflow.pending
        seen = delivered[0][2]
        assert seen['preview']['total'] == '₹10.00' and seen['preview']['credit_limit'] == '₹8.00'
        assert_no_raw_money(seen)
        preview = next(m['data'] for m in socket.messages if m['type'] == 'draft_preview')
        assert preview['total'] == 1000  # the on-screen card still formats paise itself
        await workflow.finish()
        draft = next(m['data'] for m in socket.messages if m['type'] == 'draft')
        assert draft['preview']['total'] == 1000 and draft['confirmation_token']

    asyncio.run(scenario())


def test_policy_describes_rupee_text_not_paise():
    from hisaab_agent.agent import POLICY
    assert 'integer paise' not in POLICY
    assert '₹40.00' in POLICY and 'exactly' in POLICY


# ---------- A2: remembered references carry names and survive a discarded draft ----------

MIRA_SALE = {'items': [{'name': 'QA Juniper Rice', 'quantity': '1', 'unit': 'unit'}],
             'customer_name': 'QA Juniper Mira', 'cash_rupees': '0'}


def mira_then_discard(store):
    """Shashi #2, first request: create Mira, prepare her all-credit sale; the owner discards it."""
    registry = ToolRegistry(store, single_draft=True)
    assert registry.invoke('add_customer_by_name', {'name': 'QA Juniper Mira'})['status'] == 'created'
    assert 'draft_id' in registry.invoke('prepare_sale_by_name', dict(MIRA_SALE))
    registry.finish()
    draft = registry.draft
    store.cancel(draft['draft_id'], draft['confirmation_token'])  # the review card's Discard
    return draft


def test_follow_up_after_discard_resolves_same_customer_and_product_by_name(shashi):
    from hisaab_agent.tools import references_note, remembered_references
    store, rice, _ = shashi
    mira_then_discard(store)
    memory = store.load_agent_context()
    refs = remembered_references(store, memory)
    assert refs['customer']['name'] == 'QA Juniper Mira'
    assert [(p['id'], p['name'], p['unit']) for p in refs['products']] == [(rice['id'], 'QA Juniper Rice', 'unit')]
    note = references_note(refs)
    assert 'Last customer: "QA Juniper Mira"' in note and '"QA Juniper Rice" (piece)' in note
    assert 'same customer' in note and 'usi customer' in note and 'అదే' in note
    # Follow-up: "another all-credit sale of 2 pieces of the same product for the same customer".
    follow = ToolRegistry(store, memory=memory, single_draft=True)
    context = follow.invoke('get_context', {})
    assert context['remembered']['customer']['name'] == 'QA Juniper Mira'
    result = follow.invoke('prepare_sale_by_name', {
        'items': [{'name': refs['products'][0]['name'], 'quantity': '2', 'unit': 'unit'}],
        'customer_name': refs['customer']['name'], 'cash_rupees': '0'})
    assert result['preview']['customer'] == 'QA Juniper Mira' and result['preview']['total'] == 2000
    assert follow.draft['confirmation_token'] and store.snapshot()['sales'] == []  # still needs approval


def test_explicit_customer_switch_updates_customer_and_keeps_product(shashi):
    from hisaab_agent.tools import remembered_references
    store, rice, anu = shashi
    mira_then_discard(store)
    switch = ToolRegistry(store, memory=store.load_agent_context(), single_draft=True)
    assert switch.invoke('search_customers', {'query': 'QA Juniper Anu East'})['count'] == 1
    switch.finish()
    refs = remembered_references(store, store.load_agent_context())
    assert refs['customer'] == {'id': anu['id'], 'name': 'QA Juniper Anu East'}
    assert [p['name'] for p in refs['products']] == ['QA Juniper Rice']


def test_cancelled_workflow_discards_approval_but_keeps_references(shashi):
    from hisaab_agent.tools import remembered_references
    store, _, _ = shashi
    registry = ToolRegistry(store, single_draft=True)
    registry.invoke('prepare_sale_by_name', dict(SHASHI_SALE))
    draft = registry.draft
    registry.discard_pending()
    registry.finish('cancelled')  # e.g. the owner interrupted the voice turn
    with pytest.raises(Exception):
        store.commit(draft['draft_id'], True, draft['confirmation_token'])
    refs = remembered_references(store, store.load_agent_context())
    assert refs['customer']['name'] == 'QA Juniper Anu East'
    assert [p['name'] for p in refs['products']] == ['QA Juniper Rice']


def test_old_id_only_memory_and_deleted_records_are_handled(shashi):
    from hisaab_agent.tools import references_note, remembered_references
    store, rice, anu = shashi
    old = {'last_customer_id': anu['id'], 'last_product_ids': [rice['id'], 'missing-product'],
           'last_product_id': rice['id']}
    refs = remembered_references(store, old)
    assert refs['customer']['name'] == 'QA Juniper Anu East'
    assert [p['name'] for p in refs['products']] == ['QA Juniper Rice']
    gone = {'last_customer': {'id': '00000000-0000-4000-8000-000000000000', 'name': 'Ghost'},
            'last_products': [{'id': 'not-an-id', 'name': 'Ghost Rice', 'unit': 'g'}]}
    assert remembered_references(store, gone) == {'customer': None, 'products': []}
    assert remembered_references(store, None) == {'customer': None, 'products': []}
    assert 'Ghost' not in references_note(remembered_references(store, gone))


def test_adk_prompt_carries_remembered_names_after_discard(shashi, monkeypatch):
    store, _, _ = shashi
    mira_then_discard(store)
    text = 'Prepare another all-credit sale of 2 pieces of the same product for the same customer'
    follow_up = {'items': [{'name': 'QA Juniper Rice', 'quantity': '2', 'unit': 'unit'}],
                 'customer_name': 'QA Juniper Mira', 'cash_rupees': '0'}
    result, model = run_scripted(monkeypatch, store, text, [('prepare_sale_by_name', follow_up), 'Review it.'])
    prompt = request_text(model.requests[0])
    assert 'Last customer: "QA Juniper Mira"' in prompt and '"QA Juniper Rice" (piece)' in prompt
    assert '"last_customer_id"' not in prompt
    assert result['draft']['preview']['customer'] == 'QA Juniper Mira'
    assert result['draft']['preview']['total'] == 2000 and store.snapshot()['sales'] == []


def test_managed_planner_prompt_carries_remembered_names(shashi, monkeypatch):
    from hisaab_agent import managed
    from hisaab_agent.planner import Plan
    store, _, _ = shashi
    mira_then_discard(store)
    prompts = []

    async def plan(resource, prompt):
        prompts.append(prompt)
        return Plan(steps=[], clarification='Which size?')

    monkeypatch.setenv('HISAAB_RUNTIME_RESOURCE', 'projects/p/locations/l/reasoningEngines/r')
    monkeypatch.setattr(managed, 'remote_plan', plan)
    asyncio.run(managed.run_managed(store, 'same customer, same product, 2 pieces', 'text'))
    assert 'Last customer: "QA Juniper Mira"' in prompts[0] and '"QA Juniper Rice" (piece)' in prompts[0]
    assert '"last_customer_id"' not in prompts[0]


def test_voice_get_context_returns_remembered_names(shashi):
    from types import SimpleNamespace
    from app.live import LiveWorkflows

    class Socket:
        async def send_json(self, data):
            pass

    async def scenario():
        store, _, _ = shashi
        mira_then_discard(store)
        delivered = []

        async def respond(results):
            delivered.extend(results)

        workflow = LiveWorkflows(Socket(), store, respond)
        await workflow.start([SimpleNamespace(id='ctx-1', name='get_context', args={})])
        await workflow.pending
        remembered = delivered[0][2]['remembered']
        assert remembered['customer']['name'] == 'QA Juniper Mira'
        assert [p['name'] for p in remembered['products']] == ['QA Juniper Rice']

    asyncio.run(scenario())


def test_policy_says_same_customer_means_remembered_names():
    from hisaab_agent.agent import POLICY
    assert 'same customer' in POLICY and 'get_context' in POLICY and 'అదే' in POLICY


# ---------- A3: never create a near-duplicate customer without asking ----------

def test_similar_customer_name_asks_before_creating(shashi):
    store, _, _ = shashi
    store.add_customer('Ramesh', 0)
    registry = ToolRegistry(store)
    before = len(store.catalogue('customers'))
    result = registry.invoke('add_customer_by_name', {'name': 'Rameshh'})
    assert result['status'] == 'similar_found'
    assert result['similar'] == ['Ramesh']
    assert result['ask'] == 'Is this Ramesh or a new customer?'
    assert len(store.catalogue('customers')) == before
    assert store.find_exact_name('customers', 'rameshh') is None


def test_similar_customer_created_only_after_owner_confirms_new(shashi):
    store, _, _ = shashi
    store.add_customer('Ramesh', 0)
    registry = ToolRegistry(store)
    created = registry.invoke('add_customer_by_name', {'name': 'Rameshh', 'credit_limit_rupees': '50',
                                                       'confirmed_new': True})
    assert created['status'] == 'created' and created['customer']['credit_limit'] == 5000
    assert store.find_exact_name('customers', 'rameshh')['id'] == created['customer']['id']


def test_distinct_customer_name_is_created_directly(shashi):
    store, _, _ = shashi
    store.add_customer('Ramesh', 0)
    result = ToolRegistry(store).invoke('add_customer_by_name', {'name': 'Lakshmi'})
    assert result['status'] == 'created' and result['customer']['name'] == 'Lakshmi'
    exact = ToolRegistry(store).invoke('add_customer_by_name', {'name': 'Ramesh'})
    assert 'already exists' in exact['error']


def test_policy_asks_same_person_or_new():
    from hisaab_agent.agent import POLICY
    assert 'confirmed_new' in POLICY and 'same person or a new customer' in POLICY


# ---------- A4: "undo Ravi's last sale" finds the sale; the owner confirms in the app ----------

def committed_sale(store, customer, product, quantity, cash_paise=None):
    draft = store.prepare({'customer_id': customer['id'] if customer else None,
                           'items': [{'product_id': product['id'], 'quantity': quantity}], 'cash_paise': cash_paise})
    return store.commit(draft['draft_id'], True, draft['confirmation_token'])


def test_find_last_sale_returns_latest_live_sale_for_customer(shashi):
    store, rice, anu = shashi
    ravi = store.add_customer('Ravi', 0)
    older = committed_sale(store, anu, rice, 1, 0)
    latest_ravi = committed_sale(store, ravi, rice, 2, 0)
    voided = committed_sale(store, anu, rice, 1)
    store.void_sale(voided['transaction_id'], 'Entered twice', '6b1b3c1e-2f6a-4e4e-9b1a-3c1d2e3f4a5b')
    before = store.snapshot()
    registry = ToolRegistry(store)
    seen = registry.invoke_for_model('find_last_sale', {'customer_name': 'QA Juniper Anu East'})
    assert seen['status'] == 'found' and seen['sale_id'] == older['transaction_id']
    assert seen['total'] == '₹10.00' and seen['summary'] == 'QA Juniper Rice 1 pc'
    assert 'owner' in seen['note']
    assert registry.undo_candidate == {'sale_id': older['transaction_id'], 'customer': 'QA Juniper Anu East',
                                       'summary': 'QA Juniper Rice 1 pc', 'total': 1000, 'credit': 1000}
    assert store.snapshot() == before  # read-only: nothing was voided
    anyone = ToolRegistry(store)
    assert anyone.invoke('find_last_sale', {})['sale_id'] == latest_ravi['transaction_id']
    assert anyone.undo_candidate['customer'] == 'Ravi' and anyone.undo_candidate['total'] == 2000


def test_find_last_sale_without_a_sale_sets_no_candidate(shashi):
    store, _, _ = shashi
    registry = ToolRegistry(store)
    result = registry.invoke('find_last_sale', {'customer_name': 'QA Juniper Anu East'})
    assert result['status'] == 'not_found' and registry.undo_candidate is None


def test_undo_tool_is_owner_only_and_no_tool_can_void(shashi):
    store, _, _ = shashi
    owner = ToolRegistry(store)
    assert 'find_last_sale' in owner.interactive_tools()
    assert not any('void' in key for key in owner.functions)
    store.role = 'operator'
    assert 'find_last_sale' not in ToolRegistry(store).functions


def test_run_command_returns_undo_candidate_without_voiding(shashi, monkeypatch):
    store, rice, anu = shashi
    sale = committed_sale(store, anu, rice, 1, 0)
    result, _ = run_scripted(monkeypatch, store, "undo Anu East's last sale",
                             [('find_last_sale', {'customer_name': 'QA Juniper Anu East'}),
                              'Confirm the undo in the app.'])
    assert result['undo_candidate']['sale_id'] == sale['transaction_id']
    assert result['undo_candidate']['total'] == 1000 and result['draft'] is None
    assert not store.recent('sales')[0].get('voided_at')


def test_chat_endpoints_pass_undo_candidate_through(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from app.security import Security
    from hisaab_agent import agent
    import app.main as main
    monkeypatch.delenv('K_SERVICE', raising=False)
    monkeypatch.setenv('HISAAB_MODE', 'local')
    monkeypatch.delenv('HISAAB_LOCAL_ORIGIN', raising=False)
    monkeypatch.setattr(main, 'security', Security())
    monkeypatch.setattr(main, 'local_store', Store(tmp_path / 'local.sqlite3'))
    candidate = {'sale_id': 's1', 'customer': 'Ravi', 'summary': 'Rice 1 kg', 'total': 6000, 'credit': 0}

    async def fake(store, text, channel='text', read_only=False, progress=None):
        return {'reply': 'Confirm in the app.', 'draft': None, 'workflow': None, 'undo_candidate': candidate}

    monkeypatch.setattr(agent, 'run_command', fake)
    monkeypatch.setattr(main, 'ai_configured', lambda: True)
    client = TestClient(main.app, base_url='http://127.0.0.1:8765')
    origin = {'Origin': 'http://127.0.0.1:8765'}
    body = {'text': 'undo Ravi last sale'}
    assert client.post('/api/agent/command', json=body, headers=origin).json()['undo_candidate'] == candidate
    lines = client.post('/api/agent/command/stream', json=body, headers=origin).text.splitlines()
    assert json.loads(lines[-1])['data']['undo_candidate'] == candidate


def test_voice_sends_undo_candidate_at_turn_end(shashi):
    from types import SimpleNamespace
    from app.live import LiveWorkflows

    class Socket:
        def __init__(self):
            self.messages = []

        async def send_json(self, data):
            self.messages.append(data)

    async def scenario():
        store, rice, anu = shashi
        sale = committed_sale(store, anu, rice, 1, 0)
        socket = Socket()

        async def respond(results):
            pass

        workflow = LiveWorkflows(socket, store, respond)
        await workflow.start([SimpleNamespace(id='u-1', name='find_last_sale',
                                              args={'customer_name': 'QA Juniper Anu East'})])
        await workflow.pending
        assert all(m['type'] != 'undo_candidate' for m in socket.messages)
        await workflow.finish()
        message = next(m for m in socket.messages if m['type'] == 'undo_candidate')
        assert message['data']['sale_id'] == sale['transaction_id'] and message['data']['total'] == 1000

    asyncio.run(scenario())


def test_policy_undo_is_confirmed_by_owner():
    from hisaab_agent.agent import POLICY
    assert 'find_last_sale' in POLICY and 'owner confirms' in POLICY


# ---------- integration: spoken packet/box/piece units for sales and stock receipts ----------
def test_sale_and_restock_accept_spoken_counted_units(tmp_path):
    from app.core import Store
    store = Store(str(tmp_path / 'units.sqlite3'))
    store.add_product('Colgate 100g', 'unit', 5500, 20, 5, display_unit='packet', pack_size='100 g')
    store.add_product('Matchbox', 'unit', 200, 50, 5, display_unit='box')
    for unit in ('packet', 'packets', 'pkt', 'piece', 'pcs', 'unit'):
        result = ToolRegistry(store).invoke('prepare_sale_by_name', {
            'items': [{'name': 'Colgate 100g', 'quantity': '2', 'unit': unit}], 'customer_name': ''})
        assert 'error' not in result, (unit, result)
        assert result['preview']['items'][0]['quantity'] == 2
    sale = ToolRegistry(store).invoke('prepare_sale_by_name', {
        'items': [{'name': 'Matchbox', 'quantity': '3', 'unit': 'boxes'}], 'customer_name': ''})
    assert 'error' not in sale
    restock = ToolRegistry(store).invoke('prepare_restock_by_name',
                                         {'product_name': 'Colgate 100g', 'quantity': '10', 'unit': 'packets'})
    assert 'error' not in restock
    wrong = ToolRegistry(store).invoke('prepare_sale_by_name', {
        'items': [{'name': 'Colgate 100g', 'quantity': '2', 'unit': 'kg'}], 'customer_name': ''})
    assert 'error' in wrong


def test_stock_summary_reaches_model_in_the_display_unit(tmp_path):
    from app.core import Store
    store = Store(str(tmp_path / 'summary.sqlite3'))
    store.add_product('Colgate 100g', 'unit', 5500, 20, 5, display_unit='packet', pack_size='100 g')
    row = ToolRegistry(store).invoke_for_model('business_report', {'kind': 'stock_summary'})['products'][0]
    assert row['stock'] == '20 packets' and row['quantity'] == '20 packets' and row['threshold'] == '5 packets'


def test_remembered_names_are_used_only_when_the_owner_refers_to_them():
    """Real Gemini, 2026-12-06: 'Sell 1 toothpaste' reused the remembered customer and size."""
    from hisaab_agent.agent import POLICY
    from hisaab_agent.tools import references_note
    note = references_note({'customer': {'id': '1', 'name': 'Ramesh'},
                            'products': [{'id': '2', 'name': 'Colgate', 'unit': 'unit'}]})
    for text in (note, POLICY):
        assert 'only when the owner refers to them' in text
        assert 'names no customer is a walk-in sale' in text
        assert 'matches several products' in text


def test_counted_unit_words_must_match_how_the_product_is_counted(tmp_path):
    """Review finding: '2 box' of a piece-counted product billed 2 pieces."""
    from app.core import Store
    store = Store(str(tmp_path / 'counted.sqlite3'))
    store.add_product('Matches', 'unit', 200, 50, 5)  # old-style product: pieces
    store.add_product('Parle-G', 'unit', 1000, 50, 5, display_unit='packet')
    sale = lambda name, unit: ToolRegistry(store).invoke('prepare_sale_by_name', {
        'items': [{'name': name, 'quantity': '2', 'unit': unit}], 'customer_name': ''})
    assert 'packets' in sale('Parle-G', 'box')['error']
    assert 'pieces' in sale('Matches', 'packet')['error']
    for name, unit in (('Matches', 'pcs'), ('Matches', 'piece'), ('Parle-G', 'packets'), ('Parle-G', 'unit'),
                       ('Parle-G', 'piece')):
        assert 'error' not in sale(name, unit), (name, unit)
    restock = ToolRegistry(store).invoke('prepare_restock_by_name',
                                         {'product_name': 'Matches', 'quantity': '1', 'unit': 'packet'})
    assert 'error' in restock


def test_after_a_unit_mismatch_the_model_cannot_retry_with_a_generic_unit(tmp_path):
    """Real Gemini, 2026-12-06: after the '2 box' refusal it retried with unit 'unit' and billed 2 pieces."""
    from app.core import Store
    store = Store(str(tmp_path / 'retry.sqlite3'))
    store.add_product('Matches', 'unit', 200, 50, 5)
    registry = ToolRegistry(store)
    item = lambda unit: {'items': [{'name': 'Matches', 'quantity': '2', 'unit': unit}], 'customer_name': ''}
    assert 'error' in registry.invoke('prepare_sale_by_name', item('box'))
    retry = registry.invoke('prepare_sale_by_name', item('unit'))
    assert 'error' in retry and 'ask the owner' in retry['error'].lower()
    assert registry.draft is None
    assert 'error' not in ToolRegistry(store).invoke('prepare_sale_by_name', item('unit'))  # next request is fine


def test_policy_keeps_the_owners_unit_word():
    from hisaab_agent.agent import POLICY
    assert "never change box or packet into pieces" in POLICY
