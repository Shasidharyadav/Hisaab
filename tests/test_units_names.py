"""Shared helpers: product display units (app/units.py) and similar customer names (app/names.py)."""
import pytest
from app.units import (DISPLAY_UNITS, base_unit, default_display, display_of, quantity_label,
                       price_suffix, clean_pack_size)
from app.names import similar_names


def test_every_display_unit_maps_to_a_stored_base_unit():
    assert set(DISPLAY_UNITS) == {'kg', 'g', 'l', 'ml', 'pcs', 'packet', 'box'}
    assert [base_unit(u) for u in ('kg', 'g', 'l', 'ml', 'pcs', 'packet', 'box')] == \
        ['g', 'g', 'ml', 'ml', 'unit', 'unit', 'unit']
    with pytest.raises(ValueError):
        base_unit('tonne')


def test_old_products_without_display_unit_keep_their_look():
    assert [default_display(u) for u in ('g', 'ml', 'unit')] == ['kg', 'l', 'pcs']
    assert display_of({'unit': 'unit'}) == 'pcs'
    assert display_of({'unit': 'unit', 'display_unit': 'packet'}) == 'packet'
    assert quantity_label(1500, 'g') == '1.5 kg'
    assert quantity_label(1, 'unit') == '1 pc'


def test_quantity_labels_use_the_display_unit():
    assert quantity_label(20, 'unit', 'packet') == '20 packets'
    assert quantity_label(1, 'unit', 'packet') == '1 packet'
    assert quantity_label(3, 'unit', 'box') == '3 boxes'
    assert quantity_label(1, 'unit', 'box') == '1 box'
    assert quantity_label(1500, 'g', 'g') == '1500 g'
    assert quantity_label(500, 'g', 'kg') == '500 g'
    assert quantity_label(2000, 'ml', 'l') == '2 L'
    assert quantity_label(250, 'ml', 'ml') == '250 ml'


def test_price_suffix_names_what_the_price_is_for():
    assert [price_suffix(u) for u in ('kg', 'g', 'l', 'ml', 'pcs', 'packet', 'box')] == \
        ['per kg', 'per kg', 'per litre', 'per litre', 'per piece', 'per packet', 'per box']


def test_pack_size_is_short_plain_text():
    assert clean_pack_size('  100 g ') == '100 g'
    assert clean_pack_size(None) == ''
    with pytest.raises(ValueError):
        clean_pack_size('x' * 21)
    with pytest.raises(ValueError):
        clean_pack_size('<b>')


ROWS = [{'id': '1', 'name': 'Ramesh'}, {'id': '2', 'name': 'Ravi Kumar'}, {'id': '3', 'name': 'Anu East'},
        {'id': '4', 'name': 'Suresh'}]


def test_similar_names_catch_pronunciation_slips():
    assert [r['name'] for r in similar_names('Rameshh', ROWS)] == ['Ramesh']
    assert [r['name'] for r in similar_names('Ravi', ROWS)] == ['Ravi Kumar']
    assert [r['name'] for r in similar_names('Anoo East', ROWS)] == ['Anu East']


def test_similar_names_ignore_exact_and_unrelated_names():
    assert similar_names('Ramesh', ROWS) == []  # exact duplicates are refused elsewhere
    assert similar_names('Lakshmi', ROWS) == []
    assert similar_names('', ROWS) == []
