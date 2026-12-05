"""Deterministic routes for the PWA's explicit read-only shortcut phrases."""

import asyncio
import time

from app.core import Conflict
from hisaab_agent.tools import ToolRegistry

_QUICK_REPORTS = {
    'what stock is running low?': 'low_stock',
    'show products that need restocking.': 'low_stock',
    'who has outstanding credit?': 'credit',
    'summarize the outstanding customer balances.': 'credit',
    'summarize my recorded sales and cash collections.': 'summary',
    'review my recorded sales.': 'summary',
    # Common stock-status phrasings route to the stock report rather than the model.
    'stock status': 'low_stock',
    'stock report': 'low_stock',
    'what is my stock': 'low_stock',
    "what's my stock": 'low_stock',
    'what is the stock status': 'low_stock',
    'what is my stock status': 'low_stock',
    'show stock': 'low_stock',
    'show my stock': 'low_stock',
    'show stock status': 'low_stock',
    'check stock': 'low_stock',
    'stock position': 'low_stock',
    'how is my stock': 'low_stock',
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
    'stock dikhao': ('low_stock', 'hi-latn'),
    'mera stock dikhao': ('low_stock', 'hi-latn'),
    'stock status dikhao': ('low_stock', 'hi-latn'),
    'stock report dikhao': ('low_stock', 'hi-latn'),
    'stock kitna hai': ('low_stock', 'hi-latn'),
    'stock batao': ('low_stock', 'hi-latn'),
    'stock chupinchu': ('low_stock', 'te-latn'),
    'naa stock chupinchu': ('low_stock', 'te-latn'),
    'stock status chupinchu': ('low_stock', 'te-latn'),
    'stock report chupinchu': ('low_stock', 'te-latn'),
    'stock entha undi': ('low_stock', 'te-latn'),
    'stock status cheppu': ('low_stock', 'te-latn'),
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


def localized_reply(kind, result, locale):
    low, empty, outstanding, sales, cash, paid = _LABELS[locale]
    if kind == 'low_stock':
        products = ', '.join(f"{p['name']} ({p['stock']} {p['unit']})" for p in result['products'][:5])
        return f"{low}: {result['count']}. {products}" if products else empty
    if kind == 'credit':
        customers = ', '.join(f"{c['name']} ({_rupees(c['balance'])})" for c in result['customers'][:5])
        return f"{outstanding}: {_rupees(result['outstanding'])}." + (f" {customers}" if customers else '')
    return (f"{sales}: {_rupees(result['total_sales'])}. "
            f"{cash}: {_rupees(result['cash_sales'])}. {paid}: {_rupees(result['repayments'])}.")


def _rupees(paise: int) -> str:
    return f'₹{paise // 100}.{paise % 100:02d}'


async def run_quick_report(store, kind, channel='text', progress=None, *, locale='en'):
    started = time.perf_counter()
    registry = ToolRegistry(store, channel, read_only=True, max_calls=1, progress=progress)
    result = await registry.invoke_async('business_report', {'kind': kind})
    if result.get('error'):
        raise Conflict('The report is unavailable.')
    if locale in _LABELS:
        reply = localized_reply(kind, result, locale)
    elif kind == 'low_stock':
        products = ', '.join(f"{p['name']} ({p['stock']} {p['unit']})" for p in result['products'][:5])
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
