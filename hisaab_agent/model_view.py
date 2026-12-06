"""The model-facing view of a tool result: money as rupee text, quantities as human labels.

Storage, APIs and the review card keep integer paise and integer g/ml/unit. A model that reads
`balance: 4000` says "₹4,000" (seen 2026-12-06: actual ₹40), so no raw paise may reach Gemini.
Every model path (ADK text, Gemini Live voice) passes tool results through `model_view`; the draft
kept by the registry for the UI is never changed.
"""
from app.core import rupees
from app.units import display_of, price_suffix, quantity_label

# Keys that always hold integer paise in store rows, previews, receipts, reports and movements.
_MONEY = frozenset({
    'balance', 'credit_limit', 'limit', 'headroom', 'total', 'cash', 'credit', 'prior_balance', 'new_balance',
    'outstanding', 'total_sales', 'cash_sales', 'credit_sales', 'repayments', 'recorded_cash_inflow',
    'credit_reversed', 'amount',
})
# Keys that hold integer g / ml / unit when the same record names its base unit.
_QUANTITY = frozenset({
    'stock', 'threshold', 'quantity', 'available', 'remaining', 'requested', 'suggested_quantity',
    'typical_quantity',
})
_BASE_UNITS = frozenset({'g', 'ml', 'unit'})
_STOCK_MOVES = frozenset({'amount', 'prior_value', 'new_value'})
_HIDDEN = frozenset({'basis', 'confirmation_token'})


def money(paise):
    return '-' + rupees(-paise) if paise < 0 else rupees(paise)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _row(row):
    unit = row.get('unit')
    base = unit if unit in _BASE_UNITS else None
    display = row.get('display_unit')
    kind = row.get('kind')
    # Repayment previews/movements move paise; restock previews/movements move stock.
    paise_move = unit == 'paise' or kind == 'repayment'
    stock_move = kind == 'restock' and not paise_move
    out = {}
    for key, value in row.items():
        if key in _HIDDEN:
            continue
        if not _is_int(value):
            out[key] = model_view(value)
            continue
        if key.endswith('_paise'):
            out[key[:-len('_paise')]] = money(value)
        elif key in _STOCK_MOVES and (paise_move or stock_move):
            if paise_move:
                out[key] = money(value)
            else:
                out[key] = quantity_label(value, base, display) if base else value
        elif key == 'credit_limit' and value == 0:
            out[key] = 'no limit'
        elif key == 'price':
            out[key] = money(value) + (' ' + price_suffix(display_of(row)) if base else '')
        elif key in _QUANTITY and base:
            out[key] = quantity_label(value, base, display)
        elif key in _MONEY or key == 'requested':
            out[key] = money(value)
        else:
            out[key] = value
    if base and _is_int(row.get('stock')):
        out['quantity'] = quantity_label(row['stock'], base, display)
    return out


def model_view(value):
    """Return a copy of a tool result that is safe and unambiguous for a model to read."""
    if isinstance(value, dict):
        return _row(value)
    if isinstance(value, (list, tuple)):
        return [model_view(item) for item in value]
    return value
