"""Firestore twin of tests/test_products.py: display units, pack sizes and owner product edits.
Runs only against an isolated Firestore emulator, never production."""
import os, uuid
import pytest
if not os.getenv('FIRESTORE_EMULATOR_HOST'):
    pytest.skip('Firestore emulator not configured', allow_module_level=True)
from google.cloud import firestore
from app.firestore_store import FirestoreStore, digest
from app.core import Conflict


@pytest.fixture
def shop():
    db = firestore.Client(project='hisaab-test')
    return FirestoreStore(db, str(uuid.uuid4()), 'owner-a')


def name_entry(shop, folded):
    snap = shop.col('names').document(digest('products:' + folded)).get()
    return snap.to_dict() if snap.exists else None


def test_add_product_display_unit_and_pack_size(shop):
    rice = shop.add_product('Rice', 'g', 6000, 5000, 1000)
    paste = shop.add_product('Toothpaste 100 g', 'unit', 5500, 100, 10, display_unit='packet', pack_size=' 100 g ')
    assert (rice['display_unit'], rice['pack_size']) == ('kg', '')
    assert (paste['display_unit'], paste['pack_size']) == ('packet', '100 g')
    assert {p['name']: p for p in shop.snapshot()['products']} == {'Rice': rice, 'Toothpaste 100 g': paste}
    for unit, display, pack in [('g', 'packet', ''), ('unit', 'kg', ''), ('g', 'tonne', ''), ('unit', 'box', 'x' * 21)]:
        with pytest.raises(Conflict):
            shop.add_product('Bad', unit, 100, 1, 0, display_unit=display, pack_size=pack)
    assert name_entry(shop, 'bad') is None
    assert shop.summary()['product_count'] == 2


def test_update_product_fields_and_low_stock(shop):
    rice = shop.add_product('Rice', 'g', 6000, 5000, 1000)
    updated = shop.update_product(rice['id'], {'price': 6500, 'threshold': 5000, 'display_unit': 'g', 'pack_size': '25 kg bag'})
    assert updated == {**rice, 'price': 6500, 'threshold': 5000, 'display_unit': 'g', 'pack_size': '25 kg bag'}
    assert shop.snapshot()['products'] == [updated]
    assert [p['name'] for p in shop.low_stock()] == ['Rice']
    shop.update_product(rice['id'], {'threshold': 10})
    assert shop.low_stock() == []


def test_invalid_edits_change_nothing(shop):
    soap = shop.add_product('Soap', 'unit', 2500, 20, 2)
    for changes in ({}, {'stock': 10}, {'unit': 'g'}, {'price': 0}, {'threshold': -1}, {'display_unit': 'kg'},
                    {'pack_size': 'y' * 21}, {'name': '  '}):
        with pytest.raises(Conflict):
            shop.update_product(soap['id'], changes)
    with pytest.raises(Conflict):
        shop.update_product(str(uuid.uuid4()), {'price': 100})
    assert shop.snapshot()['products'] == [soap]


def test_rename_moves_the_unique_name_entry_atomically(shop):
    rice = shop.add_product('Rice', 'g', 6000, 5000, 1000)
    dal = shop.add_product('Dal', 'g', 9000, 5000, 1000)
    with pytest.raises(Conflict):
        shop.update_product(rice['id'], {'name': 'DAL', 'price': 1})
    assert shop.read('products', rice['id']) == rice          # nothing half-applied
    assert name_entry(shop, 'rice') == {'id': rice['id']} and name_entry(shop, 'dal') == {'id': dal['id']}
    assert shop.update_product(rice['id'], {'name': 'RICE'})['name'] == 'RICE'   # case-only rename
    assert name_entry(shop, 'rice') == {'id': rice['id']}
    shop.update_product(rice['id'], {'name': 'Basmati rice'})
    assert name_entry(shop, 'rice') is None
    assert name_entry(shop, 'basmati rice') == {'id': rice['id']}
    assert shop.find_exact_name('products', 'basmati rice')['id'] == rice['id']
    shop.add_product('Rice', 'g', 5000, 0, 0)                  # the old name is free again
    with pytest.raises(Conflict):
        shop.add_product('basmati RICE', 'g', 5000, 0, 0)


def test_old_product_without_display_fields_keeps_working(shop):
    old_id = str(uuid.uuid4())
    old = {'id': old_id, 'name': 'Old soap', 'unit': 'unit', 'price': 2500, 'stock': 20, 'threshold': 2, 'basis': 1}
    shop.ref('products', old_id).set(old)
    shop.col('names').document(digest('products:old soap')).set({'id': old_id})
    assert shop.snapshot()['products'] == [old]
    assert shop.update_product(old_id, {'pack_size': '75 g'}) == {**old, 'pack_size': '75 g'}
    assert shop.update_product(old_id, {'display_unit': 'box'})['display_unit'] == 'box'


def test_price_edit_makes_an_open_draft_stale(shop):
    rice = shop.add_product('Rice', 'g', 6000, 5000, 1000)
    draft = shop.prepare({'customer_id': None, 'items': [{'product_id': rice['id'], 'quantity': 1000}], 'cash_paise': None})
    shop.update_product(rice['id'], {'price': 6500})
    with pytest.raises(Conflict):
        shop.commit(draft['draft_id'], True, draft['confirmation_token'])
