"""Transactional collection version markers for local incremental snapshots.

Opaque random markers change on all source-table mutations in the same transaction.
Record changes are bounded; no persistent browser storage. A restored DB cannot reuse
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
RECORDS = 'local_record_changes_v1'
RECORD_KINDS = ('products', 'customers')
RETAIN = 2048
MAX_PATCH = 200


def initialize(c, *, record_changes=False):
    c.execute(f'CREATE TABLE IF NOT EXISTS {TABLE} (kind TEXT PRIMARY KEY, version TEXT NOT NULL)')
    if record_changes:
        _record_schema(c)
    for kind,(table,_) in COLLECTIONS.items():
        c.execute(f"INSERT OR IGNORE INTO {TABLE} VALUES(?,lower(hex(randomblob(16))))",(kind,))
        for event in ('INSERT','UPDATE','DELETE'):
            if kind in RECORD_KINDS and record_changes:
                _install_record_trigger(c,kind,table,event)
            else:
                _install_marker_trigger(c,kind,table,event)


def _exists(c,name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND name=?",(name,)).fetchone() is not None


def _invalidate(c,kind):
    c.execute(f"UPDATE {TABLE} SET version=lower(hex(randomblob(16))) WHERE kind=?",(kind,))
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(RECORDS,)).fetchone():
        c.execute(f'DELETE FROM {RECORDS} WHERE kind=?',(kind,))


def _record_schema(c):
    c.execute(f"""CREATE TABLE IF NOT EXISTS {RECORDS} (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL,
        prior_version TEXT NOT NULL, version TEXT NOT NULL, old_id TEXT, new_id TEXT)""")
    c.execute(f'CREATE UNIQUE INDEX IF NOT EXISTS local_record_prior_v1 ON {RECORDS}(kind,prior_version)')
    c.execute('DROP INDEX IF EXISTS local_record_kind_seq_v1')


def _install_marker_trigger(c,kind,table,event):
    old=f'hisaab_record_v1_{table}_{event.lower()}'
    name=f'hisaab_snapshot_v1_{table}_{event.lower()}'
    if _exists(c,old):
        c.execute(f'DROP TRIGGER {old}')
        _invalidate(c,kind)
    if not _exists(c,name):
        _invalidate(c,kind)
        c.execute(f"""CREATE TRIGGER {name} AFTER {event} ON {table} BEGIN
            UPDATE {TABLE} SET version=lower(hex(randomblob(16))) WHERE kind='{kind}';
        END""")


def _install_record_trigger(c,kind,table,event):
    old=f'hisaab_snapshot_v1_{table}_{event.lower()}'
    name=f'hisaab_record_v1_{table}_{event.lower()}'
    if _exists(c,old):
        c.execute(f'DROP TRIGGER {old}')
    if _exists(c,name):
        return
    _invalidate(c,kind)
    old_id='OLD.id' if event!='INSERT' else 'NULL'
    new_id='NEW.id' if event!='DELETE' else 'NULL'
    c.execute(f"""CREATE TRIGGER {name} AFTER {event} ON {table} BEGIN
        INSERT INTO {RECORDS}(kind,prior_version,version,old_id,new_id)
        SELECT kind,version,lower(hex(randomblob(16))),{old_id},{new_id} FROM {TABLE} WHERE kind='{kind}';
        UPDATE {TABLE} SET version=(SELECT version FROM {RECORDS} ORDER BY seq DESC LIMIT 1) WHERE kind='{kind}';
        DELETE FROM {RECORDS} WHERE seq <= (SELECT CASE WHEN MAX(seq)%64=0 THEN MAX(seq)-({RETAIN}-64) ELSE 0 END FROM {RECORDS});
    END""")


def read(c, since):
    versions = {row[0]: row[1] for row in c.execute(f'SELECT kind,version FROM {TABLE}')}
    token = '.'.join(versions[kind] for kind in COLLECTIONS)
    previous = dict(zip(COLLECTIONS, since.split('.'))) if since and TOKEN.fullmatch(since) else {}
    changed = {kind: c.execute(sql).fetchall() for kind, (_, sql) in COLLECTIONS.items()
               if previous.get(kind) != versions[kind]}
    return token, changed


def _record_patch(c, kind, table, previous, current):
    if previous is None:
        return None
    anchor = c.execute(f'SELECT seq FROM {RECORDS} WHERE kind=? AND prior_version=?',
                       (kind,previous)).fetchone()
    if anchor is None:
        return None
    changes = c.execute(f'''SELECT prior_version,version,old_id,new_id FROM {RECORDS}
        WHERE kind=? AND seq>=? ORDER BY seq LIMIT ?''',(kind,anchor[0],MAX_PATCH+1)).fetchall()
    if not changes or len(changes)>MAX_PATCH:
        return None
    ids=set()
    cursor=previous
    for prior,version,old_id,new_id in changes:
        if prior!=cursor:
            return None
        cursor=version
        ids.update(x for x in (old_id,new_id) if x is not None)
    if cursor!=current or len(ids)>MAX_PATCH:
        return None
    if not ids:
        return {'upserts':[],'deleted':[]}
    rows=[dict(row) for row in c.execute(
        f'SELECT * FROM {table} WHERE id IN ({",".join("?" for _ in ids)}) ORDER BY name',tuple(ids))]
    return {'upserts':rows,'deleted':sorted(ids-{row['id'] for row in rows})}


def read_records(c,since, *, record_changes=False):
    """One read transaction: current markers, patches and bounded replacement lists."""
    versions = {row[0]: row[1] for row in c.execute(f'SELECT kind,version FROM {TABLE}')}
    token='.'.join(versions[kind] for kind in COLLECTIONS)
    previous=dict(zip(COLLECTIONS,since.split('.'))) if since and TOKEN.fullmatch(since) else {}
    changed,patches={},{}
    for kind,(table,sql) in COLLECTIONS.items():
        before,current=previous.get(kind),versions[kind]
        if before==current:
            continue
        patch=_record_patch(c,kind,table,before,current) if record_changes and kind in RECORD_KINDS else None
        if patch is not None:
            patches[kind]=patch
        else:
            changed[kind]=c.execute(sql).fetchall()
    return token,changed,patches
