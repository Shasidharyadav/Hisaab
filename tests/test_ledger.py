"""Soft credit limits, credit-limit edits, customer ledgers, sale undo and record-creating tools."""
import inspect
import json
import re
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.core import Conflict, Store
from hisaab_agent.tools import INTERACTIVE_TOOLS, ToolRegistry

ROOT = Path(__file__).resolve().parents[1]
UNDO_REFUSAL = "Can't undo: this would make the customer's balance negative (payments already recorded)."


@pytest.fixture
def shop(tmp_path):
    store = Store(tmp_path / 'ledger.sqlite3')
    rice = store.add_product('Rice', 'g', 6000, 10000, 1000)
    milk = store.add_product('Milk', 'ml', 5000, 4000, 500)
    soap = store.add_product('Soap', 'unit', 2500, 20, 2)
    ravi = store.add_customer('Ravi', 100000)
    return store, rice, milk, soap, ravi


def sell(store, items, customer=None, cash=None):
    draft = store.prepare({'customer_id': customer['id'] if customer else None,
                           'items': [{'product_id': p['id'], 'quantity': q} for p, q in items],
                           'cash_paise': cash})
    return store.commit(draft['draft_id'], True, draft['confirmation_token'])


# 1. Soft credit limit -------------------------------------------------------

def test_over_limit_sale_warns_but_can_be_confirmed(shop):
    store, rice, *_ = shop
    small = store.add_customer('Small limit', 10000)
    draft = store.prepare({'customer_id': small['id'], 'cash_paise': 0,
                           'items': [{'product_id': rice['id'], 'quantity': 2000}]})
    preview = draft['preview']
    assert preview['issues'] == [] and preview['can_confirm'] is True
    assert preview['warnings'] == ['Over credit limit by ₹20.00']
    receipt = store.commit(draft['draft_id'], True, draft['confirmation_token'])
    assert receipt['sale']['warnings'] == ['Over credit limit by ₹20.00']
    assert store.read('customers', small['id'])['balance'] == 12000


def test_zero_limit_means_no_limit_and_warnings_always_present(shop):
    store, rice, *_ = shop
    unlimited = store.add_customer('No limit')
    assert unlimited['credit_limit'] == 0
    preview = store.prepare({'customer_id': unlimited['id'], 'cash_paise': 0,
                             'items': [{'product_id': rice['id'], 'quantity': 5000}]})['preview']
    assert preview['warnings'] == [] and preview['issues'] == [] and preview['can_confirm']
    walk_in = store.prepare({'items': [{'product_id': rice['id'], 'quantity': 1}]})['preview']
    assert walk_in['warnings'] == []
    action = store.prepare_action('restock', rice['id'], 10)['preview']
    assert action['warnings'] == []


def test_blocking_issues_still_block(shop):
    store, rice, *_ = shop
    preview = store.prepare({'cash_paise': 0, 'items': [{'product_id': rice['id'], 'quantity': 20000}]})['preview']
    assert not preview['can_confirm']
    assert 'Select a customer for credit.' in preview['issues']


def test_check_credit_reports_without_disallowing(shop):
    store, *_ = shop
    small = store.add_customer('Small', 1000)
    result = ToolRegistry(store).invoke('check_credit', {'customer_id': small['id'], 'credit_paise': 5000})
    assert result['over_limit'] is True and result['headroom'] == 1000 and result['new_balance'] == 5000
    assert 'allowed' not in result
    unlimited = store.add_customer('Unlimited', 0)
    result = ToolRegistry(store).invoke('check_credit', {'customer_id': unlimited['id'], 'credit_paise': 5000})
    assert result['over_limit'] is False and result['headroom'] is None


# 2. Edit credit limit -------------------------------------------------------

def test_set_credit_limit(shop):
    store, *_, ravi = shop
    updated = store.set_credit_limit(ravi['id'], 250000)
    assert updated == {'id': ravi['id'], 'name': 'Ravi', 'balance': 0, 'credit_limit': 250000}
    assert store.read('customers', ravi['id'])['credit_limit'] == 250000
    assert store.set_credit_limit(ravi['id'], 0)['credit_limit'] == 0
    with pytest.raises(Conflict):
        store.set_credit_limit(ravi['id'], -1)
    with pytest.raises(Conflict):
        store.set_credit_limit(str(uuid.uuid4()), 100)


def test_limit_change_invalidates_pending_draft(shop):
    store, rice, *_, ravi = shop
    draft = store.prepare({'customer_id': ravi['id'], 'cash_paise': 0,
                           'items': [{'product_id': rice['id'], 'quantity': 1000}]})
    store.set_credit_limit(ravi['id'], 1000)
    with pytest.raises(Conflict, match='Business state changed'):
        store.commit(draft['draft_id'], True, draft['confirmation_token'])


# 3. Customer ledger ---------------------------------------------------------

def test_customer_ledger_entries(shop):
    store, rice, milk, soap, ravi = shop
    other = store.add_customer('Other', 0)
    first = sell(store, [(rice, 2000), (milk, 500)], ravi, cash=5000)
    sell(store, [(soap, 1)], other, cash=0)
    sell(store, [(soap, 1)])  # walk-in
    store.movement('repayment', ravi['id'], 3000, str(uuid.uuid4()), True)
    second = sell(store, [(soap, 3)], ravi, cash=0)
    store.void_sale(second['transaction_id'], 'Wrong customer', 'req-1')

    ledger = store.customer_ledger(ravi['id'])
    assert ledger['customer'] == {'id': ravi['id'], 'name': 'Ravi', 'balance': 6500, 'credit_limit': 100000}
    kinds = [entry['kind'] for entry in ledger['entries']]
    assert kinds == ['void', 'sale', 'repayment', 'sale']
    void, voided_sale, repayment, sale = ledger['entries']
    assert sale == {'at': sale['at'], 'kind': 'sale', 'sale_id': first['transaction_id'], 'total': 14500,
                    'cash': 5000, 'credit': 9500, 'summary': sale['summary'], 'voided': False}
    assert sorted(sale['summary'].split(', ')) == ['Milk 500 ml', 'Rice 2 kg']
    assert repayment == {'at': repayment['at'], 'kind': 'repayment', 'sale_id': None, 'total': 3000,
                         'cash': 0, 'credit': 3000, 'summary': 'Payment received', 'voided': False}
    assert voided_sale['voided'] is True and voided_sale['summary'] == 'Soap 3 pcs'
    assert void['sale_id'] == second['transaction_id'] and void['summary'] == 'Undo: Wrong customer'
    assert void['credit'] == 7500 and void['total'] == 7500 and void['cash'] == 0
    assert all(isinstance(entry['at'], str) and 'T' in entry['at'] for entry in ledger['entries'])
    assert [e['at'] for e in ledger['entries']] == sorted((e['at'] for e in ledger['entries']), reverse=True)
    assert len(store.customer_ledger(ravi['id'], limit=2)['entries']) == 2
    assert [e['kind'] for e in store.customer_ledger(other['id'])['entries']] == ['sale']
    with pytest.raises(Conflict):
        store.customer_ledger(str(uuid.uuid4()))


def test_ledger_quantity_labels():
    from app.core import quantity_label, sale_summary
    assert quantity_label(1500, 'g') == '1.5 kg'
    assert quantity_label(250, 'g') == '250 g'
    assert quantity_label(1000, 'ml') == '1 L'
    assert quantity_label(1, 'unit') == '1 pc'
    assert sale_summary([{'name': 'Rice', 'quantity': 2000, 'unit': 'g'},
                         {'name': 'Sugar', 'quantity': 500, 'unit': 'g'}]) == 'Rice 2 kg, Sugar 500 g'


def test_ledger_queries_use_indexes(shop):
    store, *_ = shop
    with closing(store.connect()) as c:
        sales = ' '.join(row[-1] for row in c.execute(
            "EXPLAIN QUERY PLAN SELECT payload,created FROM sale "
            "WHERE json_extract(payload,'$.sale.customer_id')=? ORDER BY created DESC LIMIT 100", ('x',)))
        moves = ' '.join(row[-1] for row in c.execute(
            "EXPLAIN QUERY PLAN SELECT payload,created FROM movement "
            "WHERE json_extract(payload,'$.entity_id')=? ORDER BY created DESC LIMIT 100", ('x',)))
    assert 'sale_customer_created' in sales and 'TEMP B-TREE' not in sales
    assert 'movement_entity_created' in moves and 'TEMP B-TREE' not in moves


# 4. Undo (void) a sale ------------------------------------------------------

def test_void_restores_stock_credit_and_totals(shop):
    store, rice, milk, soap, ravi = shop
    kept = sell(store, [(soap, 1)], ravi, cash=0)
    receipt = sell(store, [(rice, 2000), (soap, 2)], ravi, cash=4000)
    before_totals = store.summary(include_low_stock=False)
    result = store.void_sale(receipt['transaction_id'], '  Customer returned items ', 'undo-1')
    restored = sorted([{'product_id': rice['id'], 'name': 'Rice', 'quantity': 2000, 'unit': 'g'},
                       {'product_id': soap['id'], 'name': 'Soap', 'quantity': 2, 'unit': 'unit'}],
                      key=lambda line: line['product_id'])
    assert result == {'sale_id': receipt['transaction_id'], 'voided': True, 'credit_reversed': 13000,
                      'restored': restored}
    assert store.read('products', rice['id'])['stock'] == 10000
    assert store.read('products', soap['id'])['stock'] == 19
    assert store.read('customers', ravi['id'])['balance'] == kept['sale']['credit']
    totals = store.summary(include_low_stock=False)
    assert totals['sale_count'] == before_totals['sale_count'] - 1 == 1
    assert totals['total_sales'] == kept['sale']['total']
    assert totals['cash_sales'] == 0 and totals['credit_sales'] == 2500
    assert totals['outstanding'] == 2500
    snapshot = store.snapshot()
    stored = next(s for s in snapshot['sales'] if s['transaction_id'] == receipt['transaction_id'])
    assert stored['sale'] == receipt['sale']
    assert stored['void_reason'] == 'Customer returned items' and stored['voided_by'] == 'local'
    assert stored['voided_at']
    reversal = next(m for m in snapshot['movements'] if m['kind'] == 'void')
    assert reversal['sale_id'] == receipt['transaction_id'] and reversal['entity_id'] == ravi['id']
    assert reversal['credit_reversed'] == 13000 and reversal['reason'] == 'Customer returned items'
    # Replays return the same result and change nothing.
    assert store.void_sale(receipt['transaction_id'], 'Customer returned items', 'undo-1') == result
    assert store.summary(include_low_stock=False) == totals
    with pytest.raises(Conflict, match='Sale already undone'):
        store.void_sale(receipt['transaction_id'], 'Again', 'undo-2')
    with pytest.raises(Conflict, match='Request ID already used'):
        store.void_sale(kept['transaction_id'], 'Other sale', 'undo-1')
    assert store.read('products', soap['id'])['stock'] == 19


def test_void_walk_in_sale_and_invalid_requests(shop):
    store, rice, *_ = shop
    receipt = sell(store, [(rice, 500)])
    with pytest.raises(Conflict):
        store.void_sale(str(uuid.uuid4()), 'Missing', 'r1')
    for reason, request_id in [('', 'r1'), ('x' * 201, 'r1'), ('Fine', ''), ('Fine', 'r' * 65), ('Fine', 5)]:
        with pytest.raises(Conflict):
            store.void_sale(receipt['transaction_id'], reason, request_id)
    result = store.void_sale(receipt['transaction_id'], 'Mistake', 'r1')
    assert result['credit_reversed'] == 0 and store.read('products', rice['id'])['stock'] == 10000
    assert store.summary(include_low_stock=False)['sale_count'] == 0


def test_void_refuses_to_make_balance_negative(shop):
    store, rice, *_, ravi = shop
    receipt = sell(store, [(rice, 1000)], ravi, cash=0)
    store.movement('repayment', ravi['id'], 6000, str(uuid.uuid4()), True)
    with pytest.raises(Conflict, match=re.escape(UNDO_REFUSAL)):
        store.void_sale(receipt['transaction_id'], 'Mistake', 'r1')
    assert store.read('products', rice['id'])['stock'] == 9000
    assert store.summary(include_low_stock=False)['sale_count'] == 1


def test_void_totals_survive_a_verified_rebuild(tmp_path):
    from app.local_totals import history_totals
    path = tmp_path / 'rebuild.sqlite3'
    store = Store(path)
    rice = store.add_product('Rice', 'g', 6000, 10000, 1000)
    buyer = store.add_customer('Buyer', 0)
    sell(store, [(rice, 1000)], buyer, cash=1000)
    voided = sell(store, [(rice, 2000)], buyer, cash=0)
    store.void_sale(voided['transaction_id'], 'Mistake', 'r1')
    expected = store.summary(include_low_stock=False)
    assert expected['sale_count'] == 1 and expected['total_sales'] == 6000
    with closing(store.connect()) as c, c:
        for (name,) in c.execute("SELECT name FROM sqlite_master WHERE name LIKE 'hisaab_totals_v%'").fetchall():
            c.execute(f'DROP TRIGGER {name}')
        c.execute('DROP TABLE local_history_totals_v1')
    reopened = Store(path)
    assert reopened.summary(include_low_stock=False) == expected
    with closing(reopened.connect()) as c:
        assert all(expected[k] == v for k, v in history_totals(c).items())


def test_legacy_v1_triggers_are_replaced(tmp_path):
    path = tmp_path / 'legacy.sqlite3'
    Store(path)
    with closing(sqlite3.connect(path)) as c:
        names = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
    assert not any(name.startswith('hisaab_totals_v1_') for name in names)
    assert any(name.startswith('hisaab_totals_v2_') for name in names)


def test_void_is_not_an_ai_tool(shop):
    store, *_ = shop
    registry = ToolRegistry(store)
    assert not any('void' in key or 'undo' in key for key in registry.functions)


def test_voided_sales_excluded_from_purchase_history(shop):
    store, rice, *_, ravi = shop
    receipt = sell(store, [(rice, 1000)], ravi, cash=0)
    store.void_sale(receipt['transaction_id'], 'Mistake', 'r1')
    history = ToolRegistry(store).invoke('customer_purchase_history', {'customer_name': 'Ravi'})
    assert history['sales'] == []
    assert ToolRegistry(store).invoke('business_report', {'kind': 'top_products'})['products'] == []


def test_voided_sales_hidden_from_model_sales_listings(shop):
    store, rice, milk, soap, ravi = shop
    kept = sell(store, [(soap, 1)], ravi, cash=0)
    voided = sell(store, [(rice, 1000)], ravi, cash=0)
    store.void_sale(voided['transaction_id'], 'Mistake', 'r1')
    registry = ToolRegistry(store)
    for result in (registry.invoke('get_recent_sales', {}),
                   registry.invoke('business_report', {'kind': 'recent_sales'})):
        assert [s['transaction_id'] for s in result['sales']] == [kept['transaction_id']]
    # The limit counts live sales, so a voided sale never displaces one.
    assert [s['transaction_id'] for s in registry.invoke('get_recent_sales', {'limit': 1})['sales']] == [
        kept['transaction_id']]


# 5. Record-creating tools ---------------------------------------------------

def test_add_customer_tool_then_prepare_sale_for_new_customer(shop):
    store, *_ = shop
    registry = ToolRegistry(store, single_draft=True)
    missing = registry.invoke('prepare_sale_by_name', {
        'customer_name': 'Ramesh', 'cash_rupees': '0',
        'items': [{'name': 'Rice', 'quantity': '2', 'unit': 'kg'}]})
    assert missing['error']
    created = registry.invoke('add_customer_by_name', {'name': 'Ramesh'})
    assert created['customer']['name'] == 'Ramesh' and created['customer']['credit_limit'] == 0
    assert created['status'] == 'created'
    sale = registry.invoke('prepare_sale_by_name', {
        'customer_name': 'Ramesh', 'cash_rupees': '0',
        'items': [{'name': 'Rice', 'quantity': '2', 'unit': 'kg'}]})
    assert sale['preview']['customer_id'] == created['customer']['id']
    assert sale['preview']['credit'] == 12000 and sale['preview']['can_confirm']
    duplicate = registry.invoke('add_customer_by_name', {'name': 'ramesh'})
    assert 'already exists' in duplicate['error']
    limited = ToolRegistry(store).invoke('add_customer_by_name', {'name': 'Suresh', 'credit_limit_rupees': '500'})
    assert limited['customer']['credit_limit'] == 50000
    assert ToolRegistry(store).invoke('add_customer_by_name', {'name': 'Bad', 'credit_limit_rupees': 'lots'})['error']


def test_record_tools_require_english_letters_so_transliterated_names_match(shop):
    # Real Gemini call 2026-12-06: "రవికి 2 కిలోల బియ్యం…" created a duplicate customer 'రవి' next to 'Ravi'.
    # Names must be written in English letters, so the model searches 'Ravi' and finds the existing record.
    store, *_ = shop
    registry = ToolRegistry(store)
    before = {c['name'] for c in store.snapshot()['customers']}
    refused = registry.invoke('add_customer_by_name', {'name': 'రవి'})
    assert 'English letters' in refused['error']
    assert {c['name'] for c in store.snapshot()['customers']} == before
    assert 'English letters' in registry.invoke('add_product_by_name', {
        'name': 'బియ్యం', 'unit': 'kg', 'price_rupees': '60', 'opening_stock': '5'})['error']
    assert registry.invoke('add_customer_by_name', {'name': "D'Souza Kirana-2"})['status'] == 'created'


@pytest.mark.parametrize('unit,price,stock,alert,expected', [
    ('kg', '60', '2.5', '1', ('g', 6000, 2500, 1000)),
    ('g', '60', '750', '', ('g', 6000, 750, 0)),
    ('litre', '52.50', '10', '2', ('ml', 5250, 10000, 2000)),
    ('l', '52', '0.5', '', ('ml', 5200, 500, 0)),
    ('ml', '52', '500', '100', ('ml', 5200, 500, 100)),
    ('piece', '25', '12', '3', ('unit', 2500, 12, 3)),
    ('unit', '25', '12', '', ('unit', 2500, 12, 0)),
])
def test_add_product_tool_converts_units(shop, unit, price, stock, alert, expected):
    # Opening stock is never written by the model: the product starts at zero and the spoken
    # quantity becomes a stock-receipt draft (converted to catalogue units) for owner approval.
    store, *_ = shop
    base, paise, quantity, threshold = expected
    args = {'name': 'Sugar', 'unit': unit, 'price_rupees': price, 'opening_stock': stock}
    if alert:
        args['low_stock_alert'] = alert
    registry = ToolRegistry(store)
    result = registry.invoke('add_product_by_name', args)
    product = result['product']
    assert result['status'] == 'created'
    assert (product['unit'], product['price'], product['stock'], product['threshold']) == (base, paise, 0, threshold)
    assert store.read('products', product['id']) == product
    draft = result['restock_draft']
    assert draft['kind'] == 'movement' and 'confirmation_token' not in draft
    assert draft['preview']['kind'] == 'restock' and draft['preview']['entity_id'] == product['id']
    assert (draft['preview']['amount'], draft['preview']['prior_value'], draft['preview']['new_value']) == (
        quantity, 0, quantity)
    assert registry.draft['draft_id'] == draft['draft_id'] and registry.draft['confirmation_token']


def test_add_product_without_opening_stock_prepares_no_draft(shop):
    store, *_ = shop
    registry = ToolRegistry(store, single_draft=True)
    for name, extra in (('Sugar', {}), ('Salt', {'opening_stock': ''}), ('Jaggery', {'opening_stock': '0'})):
        result = registry.invoke('add_product_by_name', {'name': name, 'unit': 'kg', 'price_rupees': '45', **extra})
        assert result['status'] == 'created' and result['restock_draft'] is None
        assert result['product']['stock'] == 0
    assert registry.draft is None


def test_add_product_opening_stock_is_committed_only_after_owner_approval(shop):
    store, *_ = shop
    registry = ToolRegistry(store, single_draft=True)
    result = registry.invoke('add_product_by_name',
                             {'name': 'Sugar', 'unit': 'kg', 'price_rupees': '45', 'opening_stock': '50'})
    product_id = result['product']['id']
    assert store.read('products', product_id)['stock'] == 0
    draft = registry.draft
    store.commit_action(draft['draft_id'], True, draft['confirmation_token'])
    assert store.read('products', product_id)['stock'] == 50000


def test_add_product_respects_single_draft(shop):
    store, *_ = shop
    registry = ToolRegistry(store, single_draft=True)
    first = registry.invoke('prepare_restock_by_name', {'product_name': 'Rice', 'quantity': '1', 'unit': 'kg'})
    result = registry.invoke('add_product_by_name',
                             {'name': 'Sugar', 'unit': 'kg', 'price_rupees': '45', 'opening_stock': '5'})
    assert result['status'] == 'created' and result['product']['stock'] == 0
    assert result['restock_draft'] is None and 'existing draft' in result['note']
    assert registry.draft['draft_id'] == first['draft_id']
    # A second opening stock in the same request cannot replace the draft either.
    again = registry.invoke('add_product_by_name',
                            {'name': 'Salt', 'unit': 'kg', 'price_rupees': '20', 'opening_stock': '5'})
    assert again['restock_draft'] is None and registry.draft['draft_id'] == first['draft_id']
    # After one product's opening-stock draft, another prepare_* is refused.
    fresh = ToolRegistry(store, single_draft=True)
    made = fresh.invoke('add_product_by_name',
                        {'name': 'Dal', 'unit': 'kg', 'price_rupees': '90', 'opening_stock': '2'})
    assert made['restock_draft']
    assert fresh.invoke('prepare_restock_by_name', {'product_name': 'Rice', 'quantity': '1', 'unit': 'kg'})['error']


def test_add_product_requires_a_price(shop):
    store, *_ = shop
    result = ToolRegistry(store).invoke('add_product_by_name', {'name': 'Dal', 'unit': 'kg', 'opening_stock': '1'})
    assert result['error']
    assert store.find_exact_name('products', 'dal') is None
    doc = ToolRegistry(store).functions['add_product_by_name'][1].__doc__
    assert 'ask' in doc.lower() and 'price' in doc.lower()


@pytest.mark.parametrize('args', [
    {'name': 'Rice', 'unit': 'kg', 'price_rupees': '60', 'opening_stock': '1'},
    {'name': 'Dal', 'unit': 'tonne', 'price_rupees': '60', 'opening_stock': '1'},  # box is a unit now
    {'name': 'Dal', 'unit': 'piece', 'price_rupees': '60', 'opening_stock': '1.5'},
    {'name': 'Dal', 'unit': 'kg', 'price_rupees': '0', 'opening_stock': '1'},
    {'name': 'Dal', 'unit': 'kg', 'price_rupees': '60.001', 'opening_stock': '1'},
    {'name': 'Dal', 'unit': 'kg', 'price_rupees': '', 'opening_stock': '1'},
    {'name': 'Dal', 'unit': 'kg', 'price_rupees': '60', 'opening_stock': 'lots'},
])
def test_add_product_tool_rejects_bad_input(shop, args):
    store, *_ = shop
    registry = ToolRegistry(store)
    result = registry.invoke('add_product_by_name', args)
    assert result['error']
    assert store.find_exact_name('products', 'dal') is None
    assert registry.draft is None


def test_add_product_duplicate_message(shop):
    store, *_ = shop
    result = ToolRegistry(store).invoke('add_product_by_name',
                                        {'name': 'rice', 'unit': 'kg', 'price_rupees': '60', 'opening_stock': '1'})
    assert 'already exists' in result['error']


def test_record_tools_respect_read_only_and_role(shop):
    store, *_ = shop
    assert {'add_customer_by_name', 'add_product_by_name'} <= set(INTERACTIVE_TOOLS)
    assert {'add_customer_by_name', 'add_product_by_name'} <= set(ToolRegistry(store).interactive_tools())
    read_only = ToolRegistry(store, read_only=True)
    assert not any(key.startswith('add_') for key in read_only.interactive_tools())
    assert read_only.invoke('add_customer_by_name', {'name': 'Nope'})['error']
    assert store.find_exact_name('customers', 'nope') is None
    from hisaab_agent.planner import planner_instruction
    assert 'add_customer_by_name' not in planner_instruction(read_only)

    class Operator(Store):
        role = 'operator'
    operator = Operator(store.path)
    tools = ToolRegistry(operator)
    assert 'add_customer_by_name' not in tools.interactive_tools()
    assert tools.invoke('add_product_by_name', {'name': 'X', 'unit': 'kg', 'price_rupees': '1', 'opening_stock': '1'})['error']


def test_instructions_cover_record_creation_and_translation():
    from hisaab_agent.agent import POLICY
    from app.live import LIVE_INSTRUCTION
    for text in (POLICY, LIVE_INSTRUCTION):
        assert 'add_customer_by_name' in text and 'add_product_by_name' in text
        assert 'translate local-language product words' in text
        assert 'బియ్యం' in text and 'chawal' in text
        assert 'same language and script' in text
        assert 'Never create products during a sale request without asking' in text
        assert "never say you lack access to the shop's data" in text
        assert ('Adding a product creates it with zero stock; opening stock becomes a stock receipt the owner '
                'approves. Ask for the price if it was not stated.') in text


# HTTP -----------------------------------------------------------------------

class FakeSecurity:
    production = True
    origin = 'https://hisaab.example'

    def __init__(self, store):
        self.store = store
        self.role = 'owner'

    def origin_ok(self, origin):
        return origin == self.origin

    def authenticate(self, cookie):
        from app.security import Principal
        if cookie != 'a':
            raise PermissionError()
        return Principal('a', 'a', self.role)

    def store_for(self, principal):
        return self.store


@pytest.fixture
def http(shop, monkeypatch):
    from app.security import COOKIE
    security = FakeSecurity(shop[0])
    monkeypatch.setattr(main, 'security', security)
    client = TestClient(main.app, base_url='https://hisaab.example')
    client.cookies.set(COOKIE, 'a')
    client.headers['Origin'] = 'https://hisaab.example'
    return client, security, shop


def test_http_customer_default_limit_and_limit_edit(http):
    client, security, (store, *_ , ravi) = http
    created = client.post('/api/customers', json={'name': 'Default'})
    assert created.status_code == 200 and created.json()['credit_limit'] == 0
    r = client.post(f"/api/customers/{ravi['id']}/limit", json={'credit_limit': 50000})
    assert r.status_code == 200
    assert r.json() == {'id': ravi['id'], 'name': 'Ravi', 'balance': 0, 'credit_limit': 50000}
    assert client.post(f"/api/customers/{ravi['id']}/limit", json={'credit_limit': -5}).status_code in (409, 422)
    assert client.post(f"/api/customers/{ravi['id']}/limit", json={'credit_limit': '5'}).status_code == 422
    assert client.post(f"/api/customers/{uuid.uuid4()}/limit", json={'credit_limit': 5}).status_code == 409
    security.role = 'operator'
    assert client.post(f"/api/customers/{ravi['id']}/limit", json={'credit_limit': 1}).status_code == 403


def test_http_ledger_and_void(http):
    client, security, (store, rice, milk, soap, ravi) = http
    receipt = sell(store, [(rice, 1000)], ravi, cash=0)
    ledger = client.get(f"/api/customers/{ravi['id']}/ledger")
    assert ledger.status_code == 200
    body = ledger.json()
    assert body['customer']['balance'] == 6000
    assert body['entries'][0]['kind'] == 'sale' and body['entries'][0]['summary'] == 'Rice 1 kg'
    assert client.get(f"/api/customers/{uuid.uuid4()}/ledger").status_code == 409

    path = f"/api/sales/{receipt['transaction_id']}/void"
    assert client.post(path, json={'reason': '', 'request_id': 'x'}).status_code == 422
    assert client.post(path, json={'reason': 'ok', 'request_id': 'x' * 65}).status_code == 422
    security.role = 'operator'
    assert client.post(path, json={'reason': 'Mistake', 'request_id': 'v1'}).status_code == 403
    assert client.get(f"/api/customers/{ravi['id']}/ledger").status_code == 200
    security.role = 'owner'
    first = client.post(path, json={'reason': 'Mistake', 'request_id': 'v1'})
    assert first.status_code == 200
    assert first.json() == {'sale_id': receipt['transaction_id'], 'voided': True, 'credit_reversed': 6000,
                            'restored': [{'product_id': rice['id'], 'name': 'Rice', 'quantity': 1000, 'unit': 'g'}]}
    assert client.post(path, json={'reason': 'Mistake', 'request_id': 'v1'}).json() == first.json()
    again = client.post(path, json={'reason': 'Mistake', 'request_id': 'v2'})
    assert again.status_code == 409 and again.json()['detail'] == 'Sale already undone'
    entries = client.get(f"/api/customers/{ravi['id']}/ledger").json()['entries']
    assert [e['kind'] for e in entries] == ['void', 'sale'] and entries[1]['voided'] is True
    assert client.get('/api/summary').json()['sale_count'] == 0


def test_http_ledger_missing_index_is_a_clear_503(http, monkeypatch, caplog):
    from google.api_core.exceptions import FailedPrecondition
    client, _, (store, *_, ravi) = http

    def missing_index(customer_id, limit=100):
        raise FailedPrecondition('The query requires an index.')
    monkeypatch.setattr(store, 'customer_ledger', missing_index)
    with caplog.at_level('WARNING', logger='hisaab'):
        response = client.get(f"/api/customers/{ravi['id']}/ledger")
    assert response.status_code == 503
    assert response.json()['detail'] == 'Customer history is being prepared. Try again in a few minutes.'
    warnings = [r for r in caplog.records if r.levelname == 'WARNING' and r.name == 'hisaab']
    assert any('FailedPrecondition' in r.getMessage() for r in warnings)


def test_http_over_limit_sale_commits(http):
    client, _, (store, rice, *_ ) = http
    small = store.add_customer('Small', 100)
    draft = client.post('/api/drafts', json={'customer_id': small['id'], 'cash_paise': 0,
                                             'items': [{'product_id': rice['id'], 'quantity': 1000}]}).json()
    assert draft['preview']['warnings'] == ['Over credit limit by ₹59.00']
    committed = client.post(f"/api/drafts/{draft['draft_id']}/commit",
                            json={'approved': True, 'confirmation_token': draft['confirmation_token']})
    assert committed.status_code == 200


# Firestore parity without an emulator ---------------------------------------

def test_firestore_store_has_matching_ledger_methods():
    pytest.importorskip('google.cloud.firestore')
    from app.firestore_store import FirestoreStore
    for method in ('set_credit_limit', 'customer_ledger', 'void_sale', 'add_customer'):
        local = inspect.signature(getattr(Store, method))
        cloud = inspect.signature(getattr(FirestoreStore, method))
        assert list(local.parameters) == list(cloud.parameters), method
        assert [p.default for p in local.parameters.values()] == [p.default for p in cloud.parameters.values()]


# UI -------------------------------------------------------------------------

def test_draft_card_renders_warnings():
    app = (ROOT / 'static/app.js').read_text(encoding='utf-8')
    css = (ROOT / 'static/style.css').read_text(encoding='utf-8')
    assert 'p.warnings' in app and 'draft-warning' in app
    assert '.draft-warning' in css


def test_instructions_ask_for_customer_names_in_english_letters():
    # Real Gemini 2026-12-06: with only product words translated, 'రవి' was passed to the sale tool,
    # not matched to 'Ravi', and the request ran out of model calls after one correction.
    from hisaab_agent import agent
    from app.live import LIVE_INSTRUCTION
    for text in (agent.POLICY, LIVE_INSTRUCTION):
        assert 'రవి → Ravi' in text
    assert agent.MAX_MODEL_CALLS == 6


# Deployment docs ------------------------------------------------------------

def test_deployment_doc_covers_indexes_ttl_and_admin_role():
    doc = (ROOT / 'docs/DEPLOYMENT.md').read_text(encoding='utf-8')
    commands = [
        'gcloud firestore indexes composite create --project=PROJECT --collection-group=sales '
        '--query-scope=COLLECTION --field-config=field-path=payload.sale.customer_id,order=ascending '
        '--field-config=field-path=created,order=descending',
        'gcloud firestore indexes composite create --project=PROJECT --collection-group=movements '
        '--query-scope=COLLECTION --field-config=field-path=payload.entity_id,order=ascending '
        '--field-config=field-path=created,order=descending',
        'gcloud firestore fields ttls update delete_at --collection-group=admin_sessions --enable-ttl '
        '--project=PROJECT',
    ]
    setup = doc.split('## Platform admin')[0]
    step = next(line for line in setup.splitlines() if 'Firestore indexes and TTL' in line)
    assert step.lstrip()[0].isdigit()
    section = setup[setup.index(step):]
    for command in commands:
        assert command in section
    assert 'READY' in section
    # The indexes in the doc match the deployable index file.
    indexes = json.loads((ROOT / 'firestore.indexes.json').read_text(encoding='utf-8'))['indexes']
    assert {(i['collectionGroup'], i['fields'][0]['fieldPath']) for i in indexes} == {
        ('sales', 'payload.sale.customer_id'), ('movements', 'payload.entity_id')}
    # Step 2 and the admin section agree: the runtime identity needs Firebase Auth admin.
    step2 = next(line for line in setup.splitlines() if line.startswith('2. '))
    assert 'roles/firebaseauth.admin' in step2
    assert 'roles/firebaseauth.admin' in doc.split('## Platform admin')[1].split('## Architecture')[0]
