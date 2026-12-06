"""Deterministic routes for the PWA's explicit read-only shortcut phrases."""

import asyncio
import time

from app.core import Conflict
from app.units import quantity_label
from hisaab_agent.tools import ToolRegistry

_QUICK_REPORTS = {
    'what stock is running low?': 'low_stock',
    'show products that need restocking.': 'low_stock',
    'who has outstanding credit?': 'credit',
    'summarize the outstanding customer balances.': 'credit',
    'summarize my recorded sales and cash collections.': 'summary',
    'review my recorded sales.': 'summary',
    'low stock': 'low_stock',
    'show low stock': 'low_stock',
    'low stock items': 'low_stock',
    # Common stock-status phrasings route to the whole-stock summary rather than the model.
    'stock status': 'stock_summary',
    'stock report': 'stock_summary',
    'what is my stock': 'stock_summary',
    "what's my stock": 'stock_summary',
    'what is the stock status': 'stock_summary',
    'what is my stock status': 'stock_summary',
    'show stock': 'stock_summary',
    'show my stock': 'stock_summary',
    'show stock status': 'stock_summary',
    'check stock': 'stock_summary',
    'stock position': 'stock_summary',
    'how is my stock': 'stock_summary',
}


# Exact, explicitly read-only phrases only. Never fuzzy-match an instruction,
# strip a trailing mutation, or interpret an arbitrary transcript as a shortcut.
_LOCALIZED_REPORTS = {
    'ఏ సరుకుల నిల్వ తక్కువగా ఉంది?': ('low_stock', 'te'),
    'తక్కువ స్టాక్ ఉన్న సరుకులు చూపించు.': ('low_stock', 'te'),
    'ఎవరి బకాయి ఎంత ఉంది?': ('credit', 'te'),
    'బకాయి ఉన్న కస్టమర్లను చూపించు.': ('credit', 'te'),
    'నమోదైన అమ్మకాలు మరియు నగదు వసూళ్ల సారాంశం చూపించు.': ('summary', 'te'),
    'అమ్మకాల సారాంశం చూపించు.': ('summary', 'te'),
    'कौन से सामान का स्टॉक कम है?': ('low_stock', 'hi'),
    'कम स्टॉक वाले सामान दिखाओ।': ('low_stock', 'hi'),
    'किसका उधार बाकी है?': ('credit', 'hi'),
    'ग्राहकों का बकाया दिखाओ।': ('credit', 'hi'),
    'दर्ज बिक्री और नकद वसूली का सारांश दिखाओ।': ('summary', 'hi'),
    'बिक्री का सारांश दिखाओ।': ('summary', 'hi'),
    'low stock items dikhao.': ('low_stock', 'hi-latn'),
    'kiska udhaar baaki hai?': ('credit', 'hi-latn'),
    'sales aur cash collection ka summary dikhao.': ('summary', 'hi-latn'),
    'low stock unna items chupinchu.': ('low_stock', 'te-latn'),
    'evari credit baaki undi?': ('credit', 'te-latn'),
    'sales and cash collections summary chupinchu.': ('summary', 'te-latn'),
    'stock dikhao': ('stock_summary', 'hi-latn'),
    'mera stock dikhao': ('stock_summary', 'hi-latn'),
    'stock status dikhao': ('stock_summary', 'hi-latn'),
    'stock report dikhao': ('stock_summary', 'hi-latn'),
    'stock kitna hai': ('stock_summary', 'hi-latn'),
    'stock batao': ('stock_summary', 'hi-latn'),
    'stock chupinchu': ('stock_summary', 'te-latn'),
    'naa stock chupinchu': ('stock_summary', 'te-latn'),
    'stock status chupinchu': ('stock_summary', 'te-latn'),
    'stock report chupinchu': ('stock_summary', 'te-latn'),
    'stock entha undi': ('stock_summary', 'te-latn'),
    'stock status cheppu': ('stock_summary', 'te-latn'),
    'स्टॉक दिखाओ': ('stock_summary', 'hi'),
    'मेरा स्टॉक दिखाओ': ('stock_summary', 'hi'),
    'स्टॉक कितना है': ('stock_summary', 'hi'),
    'స్టాక్ చూపించు': ('stock_summary', 'te'),
    'నా స్టాక్ చూపించు': ('stock_summary', 'te'),
    'స్టాక్ ఎంత ఉంది': ('stock_summary', 'te'),
    'నిల్వ చూపించు': ('stock_summary', 'te'),
}


_END_PUNCTUATION = '?.!।'


def _normalize(text):
    # Whole-phrase match only; a trailing sentence mark is optional.
    return ' '.join(text.casefold().split()).rstrip(_END_PUNCTUATION).rstrip()


_ROUTES = {_normalize(phrase): (kind, 'en') for phrase, kind in _QUICK_REPORTS.items()}
_ROUTES.update({_normalize(phrase): route for phrase, route in _LOCALIZED_REPORTS.items()})


def quick_report(text: str) -> str | None:
    return _ROUTES.get(_normalize(text), (None, 'en'))[0]


def quick_report_locale(text: str) -> str:
    return _ROUTES.get(_normalize(text), (None, 'en'))[1]


_LABELS = {
    'te': ('తక్కువ నిల్వ ఉన్న సరుకులు', 'తక్కువ నిల్వ ఉన్న సరుకులు లేవు.', 'మొత్తం బకాయి',
           'నమోదైన అమ్మకాలు', 'అమ్మకాల నగదు', 'బకాయి వసూళ్లు'),
    'hi': ('कम स्टॉक वाले सामान', 'किसी सामान का स्टॉक कम नहीं है।', 'कुल बकाया',
           'दर्ज बिक्री', 'बिक्री से नकद', 'उधार की वसूली'),
    'hi-latn': ('Kam stock wale items', 'Kisi item ka stock kam nahi hai.', 'Kul udhaar baaki',
                'Darj sales', 'Sales se cash', 'Udhaar ki vasooli'),
    'te-latn': ('Low stock unna items', 'Low stock unna items levu.', 'Mottam baaki',
                'Namodaina sales', 'Sales cash', 'Baaki vasoollu'),
}


# (title, products word, low marker, "+N more" template, empty catalogue, sentence end)
_STOCK_LABELS = {
    'en': ('Stock', 'products', 'low', '+{n} more', 'No products in stock yet.', '.'),
    'hi': ('स्टॉक', 'सामान', 'कम', '+{n} और', 'अभी कोई सामान नहीं है।', '।'),
    'hi-latn': ('Stock', 'items', 'kam', '+{n} aur', 'Abhi koi item nahi hai.', '.'),
    'te': ('నిల్వ', 'సరుకులు', 'తక్కువ', '+{n} ఇంకా', 'ఇంకా సరుకులు లేవు.', '.'),
    'te-latn': ('Stock', 'items', 'takkuva', '+{n} inka', 'Inka items levu.', '.'),
}
STOCK_SUMMARY_LINES = 20


def stock_summary_reply(result, locale):
    title, products, low, more, empty, end = _STOCK_LABELS.get(locale, _STOCK_LABELS['en'])
    if not result['count']:
        return empty
    lines = [f"{title}: {result['count']} {products}, {result['low_count']} {low}{end}"]
    shown = result['products'][:STOCK_SUMMARY_LINES]
    lines += [f"{p['name']} {p['quantity']}" + (f' ({low})' if p['low'] else '') for p in shown]
    if result['count'] > len(shown):
        lines.append(more.format(n=result['count'] - len(shown)))
    return '\n'.join(lines)


def localized_reply(kind, result, locale):
    low, empty, outstanding, sales, cash, paid = _LABELS[locale]
    if kind == 'low_stock':
        products = _low_products(result)
        return f"{low}: {result['count']}. {products}" if products else empty
    if kind == 'credit':
        customers = ', '.join(f"{c['name']} ({_rupees(c['balance'])})" for c in result['customers'][:5])
        return f"{outstanding}: {_rupees(result['outstanding'])}." + (f" {customers}" if customers else '')
    return (f"{sales}: {_rupees(result['total_sales'])}. "
            f"{cash}: {_rupees(result['cash_sales'])}. {paid}: {_rupees(result['repayments'])}.")


def _low_products(result):
    # The product's display unit decides the label: "Toothpaste (2 packets)", "Rice (1.5 kg)".
    return ', '.join(f"{p['name']} ({quantity_label(p['stock'], p['unit'], p.get('display_unit'))})"
                     for p in result['products'][:5])


def _rupees(paise: int) -> str:
    return f'₹{paise // 100}.{paise % 100:02d}'


async def run_quick_report(store, kind, channel='text', progress=None, *, locale='en'):
    started = time.perf_counter()
    registry = ToolRegistry(store, channel, read_only=True, max_calls=1, progress=progress)
    result = await registry.invoke_async('business_report', {'kind': kind})
    if result.get('error'):
        raise Conflict('The report is unavailable.')
    if kind == 'stock_summary':
        reply = stock_summary_reply(result, locale)
    elif locale in _LABELS:
        reply = localized_reply(kind, result, locale)
    elif kind == 'low_stock':
        products = _low_products(result)
        count = result['count']
        label = 'product' if count == 1 else 'products'
        reply = f'{count} low-stock {label}. {products}' if products else 'No products are low on stock.'
    elif kind == 'credit':
        customers = ', '.join(f"{c['name']} ({_rupees(c['balance'])})" for c in result['customers'][:5])
        reply = f"Outstanding credit: {_rupees(result['outstanding'])}." + (f" {customers}" if customers else '')
    else:
        reply = (
            f"Recorded sales: {_rupees(result['total_sales'])}. "
            f"Cash from sales: {_rupees(result['cash_sales'])}. "
            f"Repayments: {_rupees(result['repayments'])}."
        )
    record = await asyncio.to_thread(registry.finish)
    return {'reply': reply, 'draft': None, 'workflow': record,
            'elapsed_ms': round((time.perf_counter() - started) * 1000, 2)}
