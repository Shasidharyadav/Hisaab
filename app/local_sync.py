"""Transactional collection version markers for local incremental snapshots.

Opaque random markers change on all source-table mutations in the same transaction.
No per-record change log or persistent browser storage. A restored DB cannot reuse
a future marker after new writes, unlike a simple incrementing counter.
"""
import re

COLLECTIONS = {
    'products': ('product', 'SELECT * FROM product ORDER BY name'),
    'customers': ('customer', 'SELECT * FROM customer ORDER BY name'),
    'sales': ('sale', 'SELECT payload FROM sale ORDER BY created DESC LIMIT 100'),
    'events': ('outbox', 'SELECT payload FROM outbox ORDER BY rowid DESC LIMIT 100'),
    'movements': ('movement', 'SELECT payload FROM movement ORDER BY created DESC LIMIT 100'),
}
TABLE = 'local_snapshot_versions_v1'
TOKEN = re.compile(r'[0-9a-f]{32}(?:\.[0-9a-f]{32}){4}')


def initialize(c):
    c.execute(f'CREATE TABLE IF NOT EXISTS {TABLE} (kind TEXT PRIMARY KEY, version TEXT NOT NULL)')
    for kind, (table, _) in COLLECTIONS.items():
        c.execute(f"INSERT OR IGNORE INTO {TABLE} VALUES(?,lower(hex(randomblob(16))))", (kind,))
        for event in ('INSERT','UPDATE','DELETE'):
            name = f'hisaab_snapshot_v1_{table}_{event.lower()}'
            # If an older backup lacks a trigger, invalidate that collection before rebuilding.
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND name=?", (name,)).fetchone() is None:
                c.execute(f"UPDATE {TABLE} SET version=lower(hex(randomblob(16))) WHERE kind=?", (kind,))
                c.execute(f"""CREATE TRIGGER {name} AFTER {event} ON {table} BEGIN
                    UPDATE {TABLE} SET version=lower(hex(randomblob(16))) WHERE kind='{kind}';
                END""")


def read(c, since):
    versions = {row[0]: row[1] for row in c.execute(f'SELECT kind,version FROM {TABLE}')}
    token = '.'.join(versions[kind] for kind in COLLECTIONS)
    previous = dict(zip(COLLECTIONS, since.split('.'))) if since and TOKEN.fullmatch(since) else {}
    changed = {kind: c.execute(sql).fetchall() for kind, (_, sql) in COLLECTIONS.items()
               if previous.get(kind) != versions[kind]}
    return token, changed
