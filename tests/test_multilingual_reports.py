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
        assert 'Rice (1 unit)' in result['reply']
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
    from hisaab_agent.quick_reports import quick_report_locale
    def forbidden():
        pytest.fail('Stock status question reached the model')
    monkeypatch.setattr('hisaab_agent.agent.configure_adk', forbidden)
    monkeypatch.delenv('HISAAB_RUNTIME_RESOURCE', raising=False)
    store = Store(tmp_path / 'stock.sqlite3')
    store.add_product('Rice', 'unit', 199, 1, 2)
    assert quick_report(text) == 'low_stock' and quick_report_locale(text) == locale
    result = asyncio.run(run_command(store, text))
    assert [x['tool'] for x in result['workflow']['steps']] == ['business_report']
    assert 'Rice (1 unit)' in result['reply']


@pytest.mark.parametrize('text', ['stock status and restock rice', 'add stock', 'stock 5 kg rice'])
def test_stock_phrasing_with_instructions_is_not_a_shortcut(text):
    assert quick_report(text) is None
