"""Product display units, pack sizes and owner product edits (SQLite store and HTTP API).

The Firestore twin of these store tests lives in tests/test_products_firestore.py (emulator only).
"""
import sqlite3
import uuid
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import main
from app.core import Conflict, Store
from app.security import Principal


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / 'products.sqlite3')


# add_product: display unit and pack size --------------------------------------------------

def test_new_products_get_the_default_display_unit_and_empty_pack_size(store):
    rice = store.add_product('Rice', 'g', 6000, 5000, 1000)
    milk = store.add_product('Milk', 'ml', 5000, 2000, 500)
    soap = store.add_product('Soap', 'unit', 2500, 20, 2)
    assert [(p['display_unit'], p['pack_size']) for p in (rice, milk, soap)] == [('kg', ''), ('l', ''), ('pcs', '')]
    assert {p['name']: (p['display_unit'], p['pack_size']) for p in store.snapshot()['products']} == {
        'Rice': ('kg', ''), 'Milk': ('l', ''), 'Soap': ('pcs', '')}


def test_packaged_goods_are_counted_with_their_display_unit_and_pack_size(store):
    small = store.add_product('Toothpaste 15 g', 'unit', 2000, 20, 5, display_unit='packet', pack_size=' 15 g ')
    large = store.add_product('Toothpaste 100 g', 'unit', 5500, 100, 10, 'packet', '100 g')
    assert (small['display_unit'], small['pack_size'], small['basis']) == ('packet', '15 g', 1)
    assert (large['display_unit'], large['pack_size']) == ('packet', '100 g')
    rows = {p['name']: p for p in store.snapshot()['products']}
    assert rows['Toothpaste 15 g'] == small and rows['Toothpaste 100 g'] == large


@pytest.mark.parametrize('unit,display,pack', [
    ('g', 'packet', ''),      # weight product cannot be shown in packets
    ('unit', 'kg', ''),       # counted product cannot be shown in kg
    ('ml', 'g', ''),          # volume is not weight
    ('g', 'tonne', ''),       # unknown display unit
    ('unit', 'box', 'x' * 21),  # pack size too long
    ('unit', 'box', '<b>'),     # pack size is plain text
    ('unit', 'box', 100),       # pack size is text, not a number
])
def test_add_product_refuses_mismatched_units_and_bad_pack_sizes(store, unit, display, pack):
    with pytest.raises(Conflict):
        store.add_product('Bad', unit, 100, 1, 0, display_unit=display, pack_size=pack)
    assert store.snapshot()['products'] == []


# update_product -----------------------------------------------------------------------------

def test_owner_edits_name_price_threshold_display_unit_and_pack_size(store):
    paste = store.add_product('Toothpaste', 'unit', 2000, 20, 5)
    updated = store.update_product(paste['id'], {'name': 'Toothpaste small', 'price': 2200, 'threshold': 8,
                                                 'display_unit': 'packet', 'pack_size': '15 g'})
    assert updated == {**paste, 'name': 'Toothpaste small', 'price': 2200, 'threshold': 8,
                       'display_unit': 'packet', 'pack_size': '15 g'}
    assert store.snapshot()['products'] == [updated]
    # Stock and the base unit never change through an edit.
    assert (updated['stock'], updated['unit'], updated['basis']) == (20, 'unit', 1)


def test_partial_edit_changes_only_the_given_fields(store):
    rice = store.add_product('Rice', 'g', 6000, 5000, 1000)
    assert store.update_product(rice['id'], {'threshold': 6000}) == {**rice, 'threshold': 6000}
    assert store.update_product(rice['id'], {'display_unit': 'g'}) == {**rice, 'threshold': 6000, 'display_unit': 'g'}
    assert store.update_product(rice['id'], {'pack_size': ''})['pack_size'] == ''


def test_threshold_edit_moves_a_product_in_and_out_of_low_stock(store):
    rice = store.add_product('Rice', 'g', 6000, 5000, 1000)
    assert store.low_stock() == []
    store.update_product(rice['id'], {'threshold': 5000})
    assert [p['name'] for p in store.low_stock()] == ['Rice']
    assert [p['name'] for p in store.summary()['low_stock']] == ['Rice']
    store.update_product(rice['id'], {'threshold': 4999})
    assert store.low_stock() == []


@pytest.mark.parametrize('changes', [
    {},                                  # nothing to change
    {'stock': 10},                       # stock only moves through Receive stock
    {'unit': 'g'},                       # base unit is fixed
    {'price': 0},                        # price must be positive
    {'price': -5},
    {'price': '10'},
    {'threshold': -1},
    {'display_unit': 'kg'},              # counted product cannot become weight
    {'display_unit': 'tonne'},
    {'pack_size': 'y' * 21},
    {'name': '   '},
    {'name': 42},
])
def test_invalid_edits_are_refused_and_change_nothing(store, changes):
    soap = store.add_product('Soap', 'unit', 2500, 20, 2)
    with pytest.raises(Conflict):
        store.update_product(soap['id'], changes)
    assert store.snapshot()['products'] == [soap]


def test_edit_unknown_product_is_refused(store):
    with pytest.raises(Conflict):
        store.update_product(str(uuid.uuid4()), {'price': 100})
    with pytest.raises(Conflict):
        store.update_product('not-an-id', {'price': 100})


def test_rename_keeps_names_unique(store):
    rice = store.add_product('Rice', 'g', 6000, 5000, 1000)
    store.add_product('Dal', 'g', 9000, 5000, 1000)
    with pytest.raises(Conflict):
        store.update_product(rice['id'], {'name': 'DAL'})
    # A case-only rename of the same product is allowed.
    assert store.update_product(rice['id'], {'name': 'RICE'})['name'] == 'RICE'
    store.update_product(rice['id'], {'name': 'Basmati rice'})
    store.add_product('Rice', 'g', 5000, 0, 0)   # the old name is free again
    with pytest.raises(Conflict):
        store.add_product('basmati RICE', 'g', 5000, 0, 0)
    assert store.find_exact_name('products', 'basmati rice')['id'] == rice['id']


def test_price_edit_makes_an_open_draft_stale(store):
    rice = store.add_product('Rice', 'g', 6000, 5000, 1000)
    draft = store.prepare({'customer_id': None, 'items': [{'product_id': rice['id'], 'quantity': 1000}],
                           'cash_paise': None})
    store.update_product(rice['id'], {'price': 6500})
    with pytest.raises(Conflict):
        store.commit(draft['draft_id'], True, draft['confirmation_token'])
    assert store.snapshot()['sales'] == []


def test_products_from_an_older_database_keep_working(tmp_path):
    path = tmp_path / 'old.sqlite3'
    with closing(sqlite3.connect(path)) as c, c:
        c.execute('CREATE TABLE product(id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, '
                  'unit TEXT NOT NULL, price INTEGER NOT NULL, stock INTEGER NOT NULL, threshold INTEGER NOT NULL, '
                  'basis INTEGER NOT NULL)')
        old_id = str(uuid.uuid4())
        c.execute('INSERT INTO product VALUES(?,?,?,?,?,?,?)', (old_id, 'Old soap', 'unit', 2500, 20, 2, 1))
    store = Store(path)
    old = store.snapshot()['products'][0]
    assert old['name'] == 'Old soap' and old['stock'] == 20
    assert old['display_unit'] in ('', None) and old['pack_size'] in ('', None)
    from app.units import display_of
    assert display_of(old) == 'pcs'
    new = store.add_product('New paste', 'unit', 2000, 5, 1, 'packet', '15 g')
    assert new['display_unit'] == 'packet'
    assert store.update_product(old_id, {'display_unit': 'box'})['display_unit'] == 'box'
    Store(path)  # migrating twice is a no-op


# HTTP API ------------------------------------------------------------------------------------

class FakeSecurity:
    production = True
    origin = 'https://hisaab.example'

    def __init__(self, tmp_path):
        self.store = Store(tmp_path / 'api.sqlite3')
        self.role = 'owner'

    def origin_ok(self, origin):
        return origin == self.origin

    def authenticate(self, cookie):
        if cookie != 'a':
            raise PermissionError()
        return Principal('a', 'a', self.role)

    def store_for(self, principal):
        return self.store


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'security', FakeSecurity(tmp_path))
    return TestClient(main.app, base_url='https://hisaab.example')


def call(client, method, path, body):
    # Bearer auth is only accepted without Origin; production browsers use the session cookie.
    from app.security import COOKIE
    client.cookies.set(COOKIE, 'a')
    return client.request(method, path, json=body, headers={'Origin': 'https://hisaab.example'})


def test_api_adds_packet_product_and_owner_edits_it(api):
    body = {'name': 'Toothpaste', 'unit': 'unit', 'price': 5500, 'stock': 100, 'threshold': 10,
            'display_unit': 'packet', 'pack_size': '100 g'}
    created = call(api, 'POST', '/api/products', body)
    assert created.status_code == 200, created.text
    product = created.json()
    assert (product['display_unit'], product['pack_size']) == ('packet', '100 g')
    edited = call(api, 'PATCH', f"/api/products/{product['id']}", {'threshold': 150, 'pack_size': '100 gm'})
    assert edited.status_code == 200, edited.text
    assert edited.json() == {**product, 'threshold': 150, 'pack_size': '100 gm'}
    state = call(api, 'GET', '/api/state', None).json()
    assert state['products'] == [edited.json()]


def test_api_old_style_product_request_still_works(api):
    r = call(api, 'POST', '/api/products', {'name': 'Rice', 'unit': 'g', 'price': 6000, 'stock': 1000, 'threshold': 0})
    assert r.status_code == 200 and r.json()['display_unit'] == 'kg'


def test_api_refuses_bad_edits(api):
    product = call(api, 'POST', '/api/products', {'name': 'Soap', 'unit': 'unit', 'price': 2500, 'stock': 20,
                                                  'threshold': 2}).json()
    path = f"/api/products/{product['id']}"
    assert call(api, 'PATCH', path, {'display_unit': 'kg'}).status_code == 409
    assert call(api, 'PATCH', path, {'price': 0}).status_code == 409
    assert call(api, 'PATCH', path, {}).status_code == 409
    assert call(api, 'PATCH', path, {'stock': 5}).status_code == 422
    assert call(api, 'PATCH', path, {'price': '10'}).status_code == 422
    assert call(api, 'PATCH', f'/api/products/{uuid.uuid4()}', {'price': 100}).status_code == 409
    assert call(api, 'POST', '/api/products', {'name': 'Rice', 'unit': 'g', 'price': 6000, 'stock': 0,
                                               'threshold': 0, 'display_unit': 'box'}).status_code == 409


def test_api_operator_cannot_edit_products(api):
    product = call(api, 'POST', '/api/products', {'name': 'Soap', 'unit': 'unit', 'price': 2500, 'stock': 20,
                                                  'threshold': 2}).json()
    main.security.role = 'operator'
    r = call(api, 'PATCH', f"/api/products/{product['id']}", {'threshold': 50})
    assert r.status_code == 403
    main.security.role = 'owner'
    assert call(api, 'GET', '/api/state', None).json()['products'] == [product]


# Assistant tool add_product_by_name ---------------------------------------------------------

@pytest.mark.parametrize('unit,stock,expected', [
    ('packet', '20', ('unit', 'packet', 20)),
    ('Packets', '20', ('unit', 'packet', 20)),
    ('box', '3', ('unit', 'box', 3)),
    ('boxes', '3', ('unit', 'box', 3)),
    ('pcs', '12', ('unit', 'pcs', 12)),
    ('piece', '12', ('unit', 'pcs', 12)),
    ('unit', '12', ('unit', 'pcs', 12)),
    ('kg', '2.5', ('g', 'kg', 2500)),
    ('g', '750', ('g', 'g', 750)),
    ('litre', '1.5', ('ml', 'l', 1500)),
    ('l', '2', ('ml', 'l', 2000)),
    ('ml', '500', ('ml', 'ml', 500)),
])
def test_add_product_tool_maps_spoken_units_to_base_and_display_unit(store, unit, stock, expected):
    from hisaab_agent.tools import ToolRegistry
    registry = ToolRegistry(store)
    result = registry.invoke('add_product_by_name', {'name': 'Item', 'unit': unit, 'price_rupees': '10',
                                                     'opening_stock': stock, 'low_stock_alert': '1'})
    base, display, quantity = expected
    product = result['product']
    assert (product['unit'], product['display_unit'], product['stock']) == (base, display, 0)
    assert product['threshold'] == (1000 if display in ('kg', 'l') else 1)
    assert result['restock_draft']['preview']['amount'] == quantity
    assert store.read('products', product['id']) == product


def test_add_product_tool_records_the_pack_size(store):
    from hisaab_agent.tools import ToolRegistry
    registry = ToolRegistry(store, single_draft=True)
    small = registry.invoke('add_product_by_name', {'name': 'Toothpaste 15 g', 'unit': 'packet', 'price_rupees': '20',
                                                    'pack_size': '15 g'})
    assert (small['product']['display_unit'], small['product']['pack_size']) == ('packet', '15 g')
    assert small['restock_draft'] is None and small['product']['stock'] == 0
    big = registry.invoke('add_product_by_name', {'name': 'Toothpaste 100 g', 'unit': 'packets', 'price_rupees': '55',
                                                  'opening_stock': '100', 'pack_size': '100 g'})
    assert big['product']['pack_size'] == '100 g' and big['product']['stock'] == 0
    assert big['restock_draft']['preview']['amount'] == 100   # owner approves the receipt


@pytest.mark.parametrize('args', [
    {'name': 'Paste', 'unit': 'packet', 'price_rupees': '20', 'pack_size': 'x' * 21},
    {'name': 'Paste', 'unit': 'packet', 'price_rupees': '20', 'opening_stock': '2.5'},
    {'name': 'Paste', 'unit': 'tube', 'price_rupees': '20'},
    {'name': 'పేస్ట్', 'unit': 'packet', 'price_rupees': '20'},
])
def test_add_product_tool_refuses_bad_packaged_goods_input(store, args):
    from hisaab_agent.tools import ToolRegistry
    registry = ToolRegistry(store)
    assert registry.invoke('add_product_by_name', args)['error']
    assert store.snapshot()['products'] == [] and registry.draft is None


def test_add_product_tool_tells_the_model_to_ask_about_packaged_goods(store):
    from hisaab_agent.tools import ToolRegistry
    doc = ToolRegistry(store).functions['add_product_by_name'][1].__doc__.lower()
    for word in ('packet', 'box', 'piece', 'pack_size', 'toothpaste', 'ask', 'never guess'):
        assert word in doc


# Server-side quantity labels use the display unit ------------------------------------------

def test_sale_summary_uses_a_display_unit_when_the_line_has_one():
    from app.core import sale_summary
    assert sale_summary([{'name': 'Paste', 'quantity': 2, 'unit': 'unit', 'display_unit': 'packet'},
                         {'name': 'Rice', 'quantity': 1500, 'unit': 'g'}]) == 'Paste 2 packets, Rice 1.5 kg'


def test_quick_stock_reports_label_quantities_with_the_display_unit(store, monkeypatch):
    import asyncio
    from hisaab_agent.agent import run_command
    monkeypatch.delenv('HISAAB_RUNTIME_RESOURCE', raising=False)
    store.add_product('Toothpaste', 'unit', 5500, 2, 5, 'packet', '100 g')
    store.add_product('Rice', 'g', 6000, 1500, 2000)
    store.add_product('Soap', 'unit', 2500, 30, 2, 'box')
    low = asyncio.run(run_command(store, 'low stock'))['reply']
    assert 'Toothpaste (2 packets)' in low and 'Rice (1.5 kg)' in low
    localized = asyncio.run(run_command(store, 'low stock items dikhao.'))['reply']
    assert 'Toothpaste (2 packets)' in localized
    lines = asyncio.run(run_command(store, 'stock status'))['reply'].splitlines()
    assert 'Toothpaste 2 packets (low)' in lines and 'Soap 30 boxes' in lines and 'Rice 1.5 kg (low)' in lines
