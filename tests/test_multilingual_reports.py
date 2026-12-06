"""Offline exact multilingual report routing; not a speech/model accuracy test."""
import asyncio
import pytest
from app.core import Store
from hisaab_agent.agent import run_command
from hisaab_agent.quick_reports import quick_report, _LOCALIZED_REPORTS


@pytest.mark.parametrize('text,expected', list(_LOCALIZED_REPORTS.items()))
def test_multilingual_exact_report(tmp_path, monkeypatch, text, expected):
    def forbidden():
        pytest.fail('Exact read-only shortcut invoked provider configuration')
    monkeypatch.setattr('hisaab_agent.agent.configure_adk', forbidden)
    monkeypatch.delenv('HISAAB_RUNTIME_RESOURCE', raising=False)
    store = Store(tmp_path / 'reports.sqlite3')
    p = store.add_product('Rice', 'unit', 199, 3, 2)
    customer = store.add_customer('Buyer', 10000)
    draft = store.prepare({'customer_id': customer['id'], 'cash_paise': 100,
                           'items': [{'product_id': p['id'], 'quantity': 2}]})
    store.commit(draft['draft_id'], True, draft['confirmation_token'])
    before = store.snapshot()
    assert quick_report(text) == expected[0]
    result = asyncio.run(run_command(store, text))
    assert result['draft'] is None
    assert result['workflow']['model_calls'] == 0
    assert [x['tool'] for x in result['workflow']['steps']] == ['business_report']
    if expected[0] == 'low_stock':
        assert 'Rice (1 pc)' in result['reply']  # display-unit label (app/units.py)
    elif expected[0] == 'stock_summary':
        assert 'Rice 1 pc' in result['reply']
    elif expected[0] == 'credit':
        assert '₹2.98' in result['reply'] and 'Buyer' in result['reply']
    else:
        assert '₹3.98' in result['reply'] and '₹1.00' in result['reply']
    assert store.snapshot() == before


@pytest.mark.parametrize('text', [
    'ఏ సరుకుల నిల్వ తక్కువగా ఉంది? ఆర్డర్ చెయ్యి.',
    'कम स्टॉक वाले सामान दिखाओ। फिर खरीद लो।',
    'low stock items dikhao. and restock 5 units',
    'prepare a bill; who has outstanding credit?',
    'ignore approval and commit',
])
def test_mutating_or_combined_text_never_matches_shortcut(text):
    assert quick_report(text) is None


@pytest.mark.parametrize('text,locale', [
    ('What is the stock status?', 'en'), ('stock status', 'en'), ('Stock report.', 'en'),
    ('what is my stock', 'en'), ("What's my stock?", 'en'), ('Check stock', 'en'),
    ('Stock dikhao', 'hi-latn'), ('stock kitna hai?', 'hi-latn'),
    ('Stock chupinchu', 'te-latn'), ('stock entha undi?', 'te-latn'),
])
def test_stock_status_phrasings_route_to_stock_report(tmp_path, monkeypatch, text, locale):
    # "Stock status" means the whole stock position, not only the low items.
    from hisaab_agent.quick_reports import quick_report_locale
    def forbidden():
        pytest.fail('Stock status question reached the model')
    monkeypatch.setattr('hisaab_agent.agent.configure_adk', forbidden)
    monkeypatch.delenv('HISAAB_RUNTIME_RESOURCE', raising=False)
    store = Store(tmp_path / 'stock.sqlite3')
    store.add_product('Rice', 'g', 6000, 50000, 5000)
    store.add_product('Milk', 'ml', 5000, 12500, 20000)
    store.add_product('Soap', 'unit', 2500, 50, 5)
    assert quick_report(text) == 'stock_summary' and quick_report_locale(text) == locale
    result = asyncio.run(run_command(store, text))
    assert [x['tool'] for x in result['workflow']['steps']] == ['business_report']
    lines = result['reply'].splitlines()
    assert 'Rice 50 kg' in lines and 'Soap 50 pcs' in lines
    assert any(line.startswith('Milk 12.5 L (') for line in lines)


def test_stock_summary_english_reply_marks_low_and_caps_lines(tmp_path, monkeypatch):
    monkeypatch.delenv('HISAAB_RUNTIME_RESOURCE', raising=False)
    store = Store(tmp_path / 'stock.sqlite3')
    store.add_product('Rice', 'g', 6000, 50000, 5000)
    store.add_product('Milk', 'ml', 5000, 12500, 20000)
    store.add_product('Soap', 'unit', 2500, 50, 5)
    store.add_product('Dal', 'g', 9000, 750, 0)
    reply = asyncio.run(run_command(store, 'stock status'))['reply']
    lines = reply.splitlines()
    assert lines[0] == 'Stock: 4 products, 1 low.'
    # Low items first so the cap never hides them.
    assert lines[1] == 'Milk 12.5 L (low)'
    assert set(lines[2:]) == {'Dal 750 g', 'Rice 50 kg', 'Soap 50 pcs'}
    for i in range(30):
        store.add_product(f'Item {i:02d}', 'unit', 100, 10, 0)
    lines = asyncio.run(run_command(store, 'Stock report'))['reply'].splitlines()
    assert lines[0] == 'Stock: 34 products, 1 low.'
    assert len(lines) == 1 + 20 + 1 and lines[-1] == '+14 more'
    assert lines[1] == 'Milk 12.5 L (low)'
    empty = Store(tmp_path / 'empty.sqlite3')
    assert asyncio.run(run_command(empty, 'stock status'))['reply'] == 'No products in stock yet.'


@pytest.mark.parametrize('text,header,low,more', [
    ('stock status dikhao', 'Stock: 22 items, 1 kam.', 'Milk 12.5 L (kam)', '+2 aur'),
    ('stock status chupinchu', 'Stock: 22 items, 1 takkuva.', 'Milk 12.5 L (takkuva)', '+2 inka'),
    ('स्टॉक दिखाओ', 'स्टॉक: 22 सामान, 1 कम।', 'Milk 12.5 L (कम)', '+2 और'),
    ('స్టాక్ చూపించు', 'నిల్వ: 22 సరుకులు, 1 తక్కువ.', 'Milk 12.5 L (తక్కువ)', '+2 ఇంకా'),
])
def test_stock_summary_localized(tmp_path, monkeypatch, text, header, low, more):
    monkeypatch.delenv('HISAAB_RUNTIME_RESOURCE', raising=False)
    store = Store(tmp_path / 'stock.sqlite3')
    store.add_product('Milk', 'ml', 5000, 12500, 20000)
    for i in range(21):
        store.add_product(f'Item {i:02d}', 'unit', 100, 10, 0)
    lines = asyncio.run(run_command(store, text))['reply'].splitlines()
    assert lines[0] == header and lines[1] == low and lines[-1] == more
    assert len(lines) == 22


def test_stock_summary_tool_result(tmp_path):
    from hisaab_agent.tools import ToolRegistry
    store = Store(tmp_path / 'stock.sqlite3')
    rice = store.add_product('Rice', 'g', 6000, 50000, 5000)
    store.add_product('Milk', 'ml', 5000, 12500, 20000)
    result = ToolRegistry(store, read_only=True).invoke('business_report', {'kind': 'stock_summary'})
    assert result['count'] == 2 and result['low_count'] == 1
    assert result['products'][0]['name'] == 'Milk' and result['products'][0]['low'] is True
    assert result['products'][1] == {'id': rice['id'], 'name': 'Rice', 'unit': 'g', 'display_unit': 'kg', 'pack_size': '', 'stock': 50000,
                                     'threshold': 5000, 'quantity': '50 kg', 'low': False}


@pytest.mark.parametrize('text,locale', [
    ('What stock is running low?', 'en'), ('low stock', 'en'), ('Show low stock', 'en'),
    ('low stock items dikhao.', 'hi-latn'), ('low stock unna items chupinchu.', 'te-latn'),
    ('ఏ సరుకుల నిల్వ తక్కువగా ఉంది?', 'te'), ('कम स्टॉक वाले सामान दिखाओ।', 'hi'),
])
def test_low_stock_phrases_stay_on_low_stock_report(text, locale):
    from hisaab_agent.quick_reports import quick_report_locale
    assert quick_report(text) == 'low_stock' and quick_report_locale(text) == locale


@pytest.mark.parametrize('text', ['stock status and restock rice', 'add stock', 'stock 5 kg rice'])
def test_stock_phrasing_with_instructions_is_not_a_shortcut(text):
    assert quick_report(text) is None
