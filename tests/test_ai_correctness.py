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
