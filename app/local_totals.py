"""Local SQLite history totals, maintained in the same transaction as source rows.

Amounts are stored as decimal integer text, not REAL or fixed-width SQL SUMs.
All writers must use Store.connect(), which registers the exact integer function.
"""
import json

TABLE = 'local_history_totals_v1'
# v2 triggers exclude voided sales. A missing v2 trigger forces a verified rebuild,
# which also drops any older-version triggers.
TRIGGER_PREFIX = 'hisaab_totals_v2_'
LEGACY_TRIGGER_PREFIXES = ('hisaab_totals_v1_',)
FIELDS = ('sale_count', 'total_sales', 'cash_sales', 'credit_sales', 'repayments')


def add_int(current, amount, sign):
    if type(amount) is not int or type(sign) is not int or sign not in (-1, 1):
        raise ValueError('Noninteger aggregate delta.')
    return str(int(current) + sign * amount)


def history_totals(c):
    """Full rebuild only: verify legacy values before installing the triggers."""
    totals = dict.fromkeys(FIELDS, 0)
    for row in c.execute('SELECT payload FROM sale'):
        receipt = json.loads(row[0])
        if receipt.get('voided_at') is not None:
            continue  # An undone sale is not part of recorded sales.
        sale = receipt['sale']
        amounts = [sale[k] for k in ('total', 'cash', 'credit')]
        if any(type(n) is not int or not 0 <= n <= 10**12 for n in amounts):
            raise ValueError('Invalid stored sale amounts.')
        totals['sale_count'] += 1
        for key, value in zip(FIELDS[1:4], amounts):
            totals[key] += value
    for row in c.execute("SELECT payload FROM movement WHERE kind='repayment'"):
        amount = json.loads(row[0])['amount']
        if type(amount) is not int or not 0 <= amount <= 10**12:
            raise ValueError('Invalid stored repayment amount.')
        totals['repayments'] += amount
    return totals


def sale_delta(alias, sign):
    paths = ('$.sale.total', '$.sale.cash', '$.sale.credit')
    invalid = ' OR '.join(
        f"json_type({alias}.payload,'{path}') IS NOT 'integer' OR "
        f"json_extract({alias}.payload,'{path}') NOT BETWEEN 0 AND 1000000000000"
        for path in paths
    )
    assignments = [f'sale_count=hisaab_add_int(sale_count,1,{sign})']
    assignments.extend(
        f"{field}=hisaab_add_int({field},json_extract({alias}.payload,'{path}'),{sign})"
        for field, path in zip(FIELDS[1:4], paths)
    )
    # Voided receipts (see Store.void_sale) do not count; marking a receipt voided is an
    # UPDATE, which subtracts the old live receipt and adds nothing for the new one.
    return (f"SELECT CASE WHEN {invalid} THEN RAISE(ABORT,'Invalid stored sale amounts.') END;"
            f"UPDATE {TABLE} SET {','.join(assignments)} WHERE singleton=1 "
            f"AND json_extract({alias}.payload,'$.voided_at') IS NULL;")


def movement_delta(alias, sign):
    value = f"json_extract({alias}.payload,'$.amount')"
    return (f"SELECT CASE WHEN {alias}.kind='repayment' AND "
            f"(json_type({alias}.payload,'$.amount') IS NOT 'integer' OR {value} NOT BETWEEN 0 AND 1000000000000) "
            "THEN RAISE(ABORT,'Invalid stored repayment amount.') END;"
            f"UPDATE {TABLE} SET repayments=hisaab_add_int(repayments,{value},{sign}) "
            f"WHERE singleton=1 AND {alias}.kind='repayment';")


def initialize(c):
    """Called under BEGIN IMMEDIATE; backfill and trigger installation are atomic."""
    c.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        sale_count TEXT NOT NULL, total_sales TEXT NOT NULL, cash_sales TEXT NOT NULL,
        credit_sales TEXT NOT NULL, repayments TEXT NOT NULL)""")
    triggers = {}
    for table, delta, update in [('sale', sale_delta, 'payload'),
                                  ('movement', movement_delta, 'kind,payload')]:
        for event, statements in [
            ('INSERT', delta('NEW', 1)),
            ('DELETE', delta('OLD', -1)),
            (f'UPDATE OF {update}', delta('OLD', -1) + delta('NEW', 1)),
        ]:
            trigger = f'{TRIGGER_PREFIX}{table}_{event.split()[0].lower()}'
            triggers[trigger] = f'CREATE TRIGGER {trigger} AFTER {event} ON {table} BEGIN {statements} END'
    existing = {row[0] for row in c.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
    if set(triggers) - existing or c.execute(f'SELECT 1 FROM {TABLE} WHERE singleton=1').fetchone() is None:
        values = history_totals(c)
        c.execute(f'INSERT OR REPLACE INTO {TABLE} VALUES(1,?,?,?,?,?)',
                  tuple(str(values[field]) for field in FIELDS))
        for trigger in existing:
            if trigger.startswith(LEGACY_TRIGGER_PREFIXES):
                c.execute(f'DROP TRIGGER IF EXISTS {trigger}')
        for trigger, sql in triggers.items():
            c.execute(f'DROP TRIGGER IF EXISTS {trigger}')
            c.execute(sql)


def read(c):
    row = c.execute(f'SELECT {",".join(FIELDS)} FROM {TABLE} WHERE singleton=1').fetchone()
    if row is None:
        raise RuntimeError('Local history totals missing; restart for a verified rebuild.')
    return {field: int(value) for field, value in zip(FIELDS, row)}
