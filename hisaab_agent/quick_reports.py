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
}


def quick_report(text: str) -> str | None:
    return _QUICK_REPORTS.get(' '.join(text.casefold().split()))


def _rupees(paise: int) -> str:
    return f'₹{paise // 100}.{paise % 100:02d}'


async def run_quick_report(store, kind, channel='text', progress=None):
    started = time.perf_counter()
    registry = ToolRegistry(store, channel, read_only=True, max_calls=1, progress=progress)
    result = await registry.invoke_async('business_report', {'kind': kind})
    if result.get('error'):
        raise Conflict('The report is unavailable.')
    if kind == 'low_stock':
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
