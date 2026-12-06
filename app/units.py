"""Product display units. Stock is still stored in integer g / ml / unit; the display unit only
decides how a quantity and a price are labelled (kg vs g, piece vs packet vs box)."""
from decimal import Decimal
import re

# display unit -> (stored base unit, price suffix). Weight is priced per kg, volume per litre,
# counted goods per item, so existing price/basis arithmetic is unchanged.
DISPLAY_UNITS = {
    'kg': ('g', 'per kg'), 'g': ('g', 'per kg'),
    'l': ('ml', 'per litre'), 'ml': ('ml', 'per litre'),
    'pcs': ('unit', 'per piece'), 'packet': ('unit', 'per packet'), 'box': ('unit', 'per box'),
}
_DEFAULT = {'g': 'kg', 'ml': 'l', 'unit': 'pcs'}
_COUNTED = {'pcs': ('pc', 'pcs'), 'packet': ('packet', 'packets'), 'box': ('box', 'boxes')}
_PACK_SIZE = re.compile(r"[\w .,/+\-()]*")


def base_unit(display):
    if display not in DISPLAY_UNITS:
        raise ValueError('Unit must be kg, g, l, ml, pcs, packet or box.')
    return DISPLAY_UNITS[display][0]


def default_display(base):
    return _DEFAULT[base]


def display_of(product):
    display = product.get('display_unit')
    return display if display in DISPLAY_UNITS and DISPLAY_UNITS[display][0] == product['unit'] \
        else default_display(product['unit'])


def quantity_label(quantity, base, display=None):
    display = display if display in DISPLAY_UNITS and DISPLAY_UNITS[display][0] == base else default_display(base)
    if display in _COUNTED:
        one, many = _COUNTED[display]
        return f"{quantity} {one if quantity == 1 else many}"
    if display in ('g', 'ml'):
        return f"{quantity} {display}"
    small, large = ('g', 'kg') if base == 'g' else ('ml', 'L')
    if quantity < 1000:
        return f"{quantity} {small}"
    return f"{(Decimal(quantity) / 1000).normalize():f} {large}"


def price_suffix(display):
    return DISPLAY_UNITS[display][1]


def clean_pack_size(value):
    text = (value or '').strip()
    if len(text) > 20 or not _PACK_SIZE.fullmatch(text):
        raise ValueError('Pack size is short text such as 100 g or 1 L (up to 20 characters).')
    return text
