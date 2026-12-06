from app.observability import observed
"""Persistent, single-shop transaction engine. Money is integer paise; quantity is integer grams/ml/units."""
import json, re, sqlite3, uuid, time, secrets, hmac, hashlib
import datetime as dt
from contextlib import closing
from threading import BoundedSemaphore
from app import local_totals, local_sync
from app import units

class Conflict(ValueError): pass


class TransactionBusy(RuntimeError):
    """The database rejected a transaction after contention."""


def integer(value, minimum=0):
    if type(value) is not int or not minimum <= value <= 10**12:
        raise Conflict('Invalid integer value.')
    return value
def name(value):
    value=value.strip()
    if not value or len(value)>120: raise Conflict('Name must contain 1–120 characters.')
    return value
def record_id(value):
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise Conflict('Invalid record ID.') from None

def versioned_preview(read, calculate, *args):
    versions = {}

    def tracked_read(kind, entity_id):
        row, version = read(kind, entity_id)
        if row is not None:
            versions[f'{kind}:{entity_id}'] = version
        return row

    return calculate(tracked_read, *args), versions

class Store:
    def __init__(self,path):
        self.path=str(path)
        self._snapshot_slots=BoundedSemaphore(2)
        with closing(self.connect()) as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS product(id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, unit TEXT NOT NULL, price INTEGER NOT NULL, stock INTEGER NOT NULL, threshold INTEGER NOT NULL, basis INTEGER NOT NULL, display_unit TEXT NOT NULL DEFAULT '', pack_size TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS customer(id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, balance INTEGER NOT NULL, credit_limit INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS draft(id TEXT PRIMARY KEY, request TEXT NOT NULL, preview TEXT NOT NULL, result TEXT, token TEXT NOT NULL, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS sale(id TEXT PRIMARY KEY, payload TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS movement(id TEXT PRIMARY KEY, kind TEXT NOT NULL, request TEXT NOT NULL, payload TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS telemetry(id TEXT PRIMARY KEY, payload TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS action_draft(id TEXT PRIMARY KEY, request TEXT NOT NULL, preview TEXT NOT NULL, token_hash TEXT NOT NULL, expires REAL NOT NULL, status TEXT NOT NULL, result TEXT);
            CREATE TABLE IF NOT EXISTS agent_context(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS workflow(id TEXT PRIMARY KEY, payload TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS briefing(id TEXT PRIMARY KEY, payload TEXT NOT NULL, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS entity_revision(kind TEXT NOT NULL, entity_id TEXT NOT NULL, revision INTEGER NOT NULL, PRIMARY KEY(kind,entity_id));
            CREATE TABLE IF NOT EXISTS draft_versions(id TEXT PRIMARY KEY, versions TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS product_folded_name ON product(hisaab_casefold(name));
            CREATE INDEX IF NOT EXISTS customer_folded_name ON customer(hisaab_casefold(name));
            CREATE INDEX IF NOT EXISTS sale_created ON sale(created DESC);
            CREATE INDEX IF NOT EXISTS movement_created ON movement(created DESC);
            CREATE INDEX IF NOT EXISTS sale_customer_created ON sale(json_extract(payload,'$.sale.customer_id'), created DESC);
            CREATE INDEX IF NOT EXISTS movement_entity_created ON movement(json_extract(payload,'$.entity_id'), created DESC);
            CREATE TRIGGER IF NOT EXISTS product_stock_revision AFTER UPDATE OF stock ON product WHEN NEW.stock != OLD.stock
            BEGIN
                INSERT INTO entity_revision VALUES('products', NEW.id, 1)
                ON CONFLICT(kind,entity_id) DO UPDATE SET revision=revision+1;
            END;
            CREATE TRIGGER IF NOT EXISTS customer_balance_revision AFTER UPDATE OF balance ON customer WHEN NEW.balance != OLD.balance
            BEGIN
                INSERT INTO entity_revision VALUES('customers', NEW.id, 1)
                ON CONFLICT(kind,entity_id) DO UPDATE SET revision=revision+1;
            END;''')
            c.commit()
            with c:
                c.execute('BEGIN IMMEDIATE')
                # Older databases predate display units: add the columns; '' means the default unit.
                columns={row[1] for row in c.execute('PRAGMA table_info(product)')}
                for column in ('display_unit','pack_size'):
                    if column not in columns:
                        c.execute(f"ALTER TABLE product ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
                local_totals.initialize(c)
                local_sync.initialize(c)
                migrate_customer_phone(c)
    def connect(self):
        c=sqlite3.connect(self.path,timeout=10)
        c.row_factory=sqlite3.Row
        # Register the same Unicode fold on every connection, including old DB migrations.
        c.create_function('hisaab_casefold', 1, str.casefold, deterministic=True)
        c.create_function('hisaab_add_int', 3, local_totals.add_int, deterministic=True)
        return c
    def add_product(self,n,unit,price,stock,threshold,display_unit=None,pack_size=''):
        p=new_product(n,unit,price,stock,threshold,display_unit,pack_size)
        try:
            with closing(self.connect()) as c,c:
                c.execute('INSERT INTO product(id,name,unit,price,stock,threshold,basis,display_unit,pack_size) '
                          'VALUES(:id,:name,:unit,:price,:stock,:threshold,:basis,:display_unit,:pack_size)',p)
        except sqlite3.IntegrityError as e: raise Conflict('Product name already exists.') from e
        return p
    def update_product(self,product_id,changes):
        pid=record_id(product_id)
        try:
            with closing(self.connect()) as c,c:
                c.execute('BEGIN IMMEDIATE')
                row=c.execute('SELECT * FROM product WHERE id=?',(pid,)).fetchone()
                if row is None: raise Conflict('Unknown product.')
                edit=product_changes(dict(row),changes)
                # Column names come from the PRODUCT_EDITS allow-list, never from the request.
                c.execute(f"UPDATE product SET {','.join(f'{k}=:{k}' for k in edit)} WHERE id=:id",{**edit,'id':pid})
                return dict(c.execute('SELECT * FROM product WHERE id=?',(pid,)).fetchone())
        except sqlite3.IntegrityError as e: raise Conflict('Product name already exists.') from e
    def add_customer(self,n,limit=0):
        n=name(n); integer(limit)
        p={'id':str(uuid.uuid4()),'name':n,'balance':0,'credit_limit':limit,'phone':''}
        try:
            with closing(self.connect()) as c,c: c.execute('INSERT INTO customer(id,name,balance,credit_limit,phone) VALUES(:id,:name,:balance,:credit_limit,:phone)',p)
        except sqlite3.IntegrityError as e: raise Conflict('Customer name already exists.') from e
        return p
    def set_credit_limit(self,customer_id,limit):
        cid=record_id(customer_id); integer(limit)
        with closing(self.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute('UPDATE customer SET credit_limit=? WHERE id=?',(limit,cid)).rowcount!=1:
                raise Conflict('Unknown customer.')
            row=c.execute('SELECT * FROM customer WHERE id=?',(cid,)).fetchone()
        return customer_public(row)
    def update_customer(self,customer_id,changes):
        cid=record_id(customer_id); changes=customer_changes(changes)
        with closing(self.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute('SELECT 1 FROM customer WHERE id=?',(cid,)).fetchone() is None: raise Conflict('Unknown customer.')
            # Same folded-name rule as Firestore's names index (COLLATE NOCASE alone is ASCII-only).
            if 'name' in changes and c.execute('SELECT 1 FROM customer WHERE hisaab_casefold(name)=? AND id!=?',
                                               (changes['name'].casefold(),cid)).fetchone():
                raise Conflict('Customer name already exists.')
            try:
                c.execute(f"UPDATE customer SET {','.join(k+'=:'+k for k in changes)} WHERE id=:id",{**changes,'id':cid})
            except sqlite3.IntegrityError as e: raise Conflict('Customer name already exists.') from e
            row=c.execute('SELECT * FROM customer WHERE id=?',(cid,)).fetchone()
        return customer_public(row)
    def delete_customer(self,customer_id):
        cid=record_id(customer_id)
        with closing(self.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            deletable(c.execute('SELECT * FROM customer WHERE id=?',(cid,)).fetchone())
            c.execute('DELETE FROM customer WHERE id=?',(cid,))
        return {'deleted':cid}
    def customer_ledger(self,customer_id,limit=100):
        cid=record_id(customer_id); limit=min(integer(limit,1),100)
        with closing(self.connect()) as c:
            c.execute('BEGIN')
            row=c.execute('SELECT * FROM customer WHERE id=?',(cid,)).fetchone()
            if row is None: raise Conflict('Unknown customer.')
            # Both reads use expression indexes (sale_customer_created, movement_entity_created).
            sales=c.execute("SELECT payload,created FROM sale WHERE json_extract(payload,'$.sale.customer_id')=? "
                            "ORDER BY created DESC LIMIT ?",(cid,limit)).fetchall()
            moves=c.execute("SELECT payload,created FROM movement WHERE json_extract(payload,'$.entity_id')=? "
                            "ORDER BY created DESC LIMIT ?",(cid,limit)).fetchall()
        return {'customer':customer_public(row),
                'entries':ledger_entries([(json.loads(x[0]),x[1]) for x in sales],
                                         [(json.loads(x[0]),x[1]) for x in moves],limit)}
    @observed('approval','void_sale')
    def void_sale(self,sale_id,reason,request_id):
        sale_id=record_id(sale_id); reason,request_id=void_inputs(reason,request_id)
        record_key='void:'+request_id
        with closing(self.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            previous=c.execute('SELECT payload FROM movement WHERE id=?',(record_key,)).fetchone()
            if previous:
                return void_replay(json.loads(previous[0]),sale_id)
            row=c.execute('SELECT payload FROM sale WHERE id=?',(sale_id,)).fetchone()
            if row is None: raise Conflict('Unknown sale.')
            receipt=json.loads(row[0])
            if receipt.get('voided_at'): raise Conflict('Sale already undone')
            sale=receipt['sale']
            products={}
            for item in sale['items']:
                found=c.execute('SELECT * FROM product WHERE id=?',(item['product_id'],)).fetchone()
                if found is not None: products[found['id']]=dict(found)
            customer=c.execute('SELECT * FROM customer WHERE id=?',(sale['customer_id'],)).fetchone() if sale.get('customer_id') else None
            plan=void_plan(receipt,products,dict(customer) if customer else None)
            for pid,stock in plan['stock'].items(): c.execute('UPDATE product SET stock=? WHERE id=?',(stock,pid))
            if plan['new_balance'] is not None: c.execute('UPDATE customer SET balance=? WHERE id=?',(plan['new_balance'],sale['customer_id']))
            created=time.time()
            record=void_record(receipt,plan,reason,request_id,'local',iso_time(created),record_key)
            # The sale facts stay unchanged. Marking the receipt voided removes it from the
            # local history totals through the sale UPDATE trigger (see app/local_totals.py).
            marked=json.dumps({**receipt,**void_marks(record)})
            c.execute('UPDATE sale SET payload=? WHERE id=?',(marked,sale_id))
            c.execute('UPDATE draft SET result=? WHERE id=? AND result IS NOT NULL',(marked,sale_id))
            c.execute('INSERT INTO movement VALUES(?,?,?,?,?)',(record_key,'void',
                      json.dumps({'kind':'void','sale_id':sale_id,'request_id':request_id},sort_keys=True),
                      json.dumps(record),created))
        return void_result(record)
    @observed('database','snapshot')
    def snapshot(self):
        # Read a coherent snapshot, then release the database before Python decoding.
        # No cached records: every request observes its own database transaction.
        # Also bound direct/internal callers that do not enter the HTTP limiter.
        with self._snapshot_slots:
            with closing(self.connect()) as c:
                c.execute('BEGIN')
                products = c.execute('SELECT * FROM product ORDER BY name').fetchall()
                customers = c.execute('SELECT * FROM customer ORDER BY name').fetchall()
                sales = c.execute('SELECT payload FROM sale ORDER BY created DESC LIMIT 100').fetchall()
                events = c.execute('SELECT payload FROM outbox ORDER BY rowid DESC LIMIT 100').fetchall()
                movements = c.execute('SELECT payload FROM movement ORDER BY created DESC LIMIT 100').fetchall()
            return {'products': [dict(x) for x in products], 'customers': [dict(x) for x in customers],
                    'sales': [json.loads(x[0]) for x in sales], 'events': [json.loads(x[0]) for x in events],
                    'movements': [json.loads(x[0]) for x in movements]}
    def snapshot_changes(self, since=None):
        # Read markers and rows under one transaction; a rollback cannot advance a marker.
        with self._snapshot_slots:
            with closing(self.connect()) as c:
                c.execute('BEGIN')
                version, changed = local_sync.read(c, since)
            rows = {kind: [dict(row) if kind in ('products','customers') else json.loads(row[0])
                           for row in values] for kind, values in changed.items()}
        return {'version': version, 'changed': rows}

    def catalogue_page(self, kind, limit=100, after=None):
        table = {'products': 'product', 'customers': 'customer'}[kind]
        limit = min(integer(limit, 1), 100)
        with closing(self.connect()) as c:
            c.execute('BEGIN')
            if after is None:
                rows = c.execute(f'SELECT * FROM {table} ORDER BY name LIMIT ?', (limit+1,)).fetchall()
            else:
                anchor = c.execute(f'SELECT name FROM {table} WHERE id=?', (record_id(after),)).fetchone()
                if anchor is None:
                    raise Conflict('Invalid catalogue cursor. Refresh the list.')
                rows = c.execute(f'SELECT * FROM {table} WHERE name>? ORDER BY name LIMIT ?',
                                 (anchor[0], limit+1)).fetchall()
        return {'items': [dict(row) for row in rows[:limit]],
                'next_cursor': rows[limit-1]['id'] if len(rows)>limit else None}

    def read(self, kind, entity_id):
        table = {'products': 'product', 'customers': 'customer'}[kind]
        with closing(self.connect()) as conn:
            row = conn.execute(f'SELECT * FROM {table} WHERE id=?', (record_id(entity_id),)).fetchone()
        return dict(row) if row is not None else None

    def catalogue(self, kind):
        table = {'products': 'product', 'customers': 'customer'}[kind]
        with closing(self.connect()) as conn:
            return [dict(row) for row in conn.execute(f'SELECT * FROM {table} ORDER BY name')]

    def find_exact_name(self, kind, folded_name):
        table = {'products': 'product', 'customers': 'customer'}[kind]
        with closing(self.connect()) as conn:
            rows = conn.execute(
                f'SELECT * FROM {table} WHERE hisaab_casefold(name)=? LIMIT 2', (folded_name,)
            ).fetchall()
        # Existing databases may contain Unicode casefold collisions. Never select one
        # arbitrarily: return None so the registry preserves ambiguity detection.
        return dict(rows[0]) if len(rows) == 1 else None

    def recent(self, kind, limit=100):
        table, order = {'sales': ('sale', 'created'), 'events': ('outbox', 'rowid'),
                        'movements': ('movement', 'created')}[kind]
        with closing(self.connect()) as conn:
            return [json.loads(row[0]) for row in conn.execute(
                f'SELECT payload FROM {table} ORDER BY {order} DESC LIMIT ?', (min(integer(limit, 1), 100),)
            )]

    def low_stock(self):
        with closing(self.connect()) as conn:
            return [dict(row) for row in conn.execute('SELECT * FROM product WHERE stock<=threshold')]

    @observed('database','summary')
    def summary(self, *, include_low_stock=True):
        with closing(self.connect()) as c:
            c.execute('BEGIN')
            summary = local_totals.read(c)
            try:
                summary['outstanding'] = c.execute('SELECT COALESCE(SUM(balance),0) FROM customer').fetchone()[0]
            except sqlite3.OperationalError as exc:
                if 'integer overflow' not in str(exc).lower():
                    raise
                summary['outstanding'] = sum(row[0] for row in c.execute('SELECT balance FROM customer'))
            if include_low_stock:
                summary['low_stock'] = [dict(row) for row in c.execute('SELECT * FROM product WHERE stock<=threshold')]
            return summary
    def _preview(self, c, calculate, *args):
        def read(kind, entity_id):
            table = 'customer' if kind == 'customers' else 'product'
            row = c.execute(f'SELECT * FROM {table} WHERE id=?', (entity_id,)).fetchone()
            version = c.execute(
                'SELECT revision FROM entity_revision WHERE kind=? AND entity_id=?', (kind, entity_id)
            ).fetchone()
            return row, version['revision'] if version else 0

        return versioned_preview(read, calculate, *args)
    def _matches_versions(self, c, draft_id, versions):
        row = c.execute('SELECT versions FROM draft_versions WHERE id=?', (draft_id,)).fetchone()
        return row is not None and json.loads(row['versions']) == versions

    @observed('database','prepare')
    def prepare(self,req):
        start=time.perf_counter()
        did=str(uuid.uuid4()); token=secrets.token_urlsafe(32)
        request=json.dumps(req)
        with closing(self.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            proposed, versions = self._preview(c, preview, req)
            c.execute('INSERT INTO draft VALUES(?,?,?,NULL,?,?)',
                      (did,request,json.dumps(proposed),token,time.time()+600))
            c.execute('INSERT INTO draft_versions VALUES(?,?)', (did, json.dumps(versions)))
        return {'draft_id':did,'confirmation_token':token,'preview':proposed,'prepare_ms':round((time.perf_counter()-start)*1000,2)}
    @observed('approval','commit')
    def commit(self,draft_id,approved,token):
        if approved is not True: raise Conflict('Explicit confirmation required.')
        start=time.perf_counter()
        with closing(self.connect()) as c,c:
            # An immutable committed receipt needs no writer reservation. Authenticate
            # before returning it, and re-read/authenticate under BEGIN IMMEDIATE for
            # every pending draft so concurrent commits and cancellation remain safe.
            d=c.execute('SELECT token,result FROM draft WHERE id=?',(draft_id,)).fetchone()
            if not d or not isinstance(token,str) or not hmac.compare_digest(token.encode(),d['token'].encode()): raise Conflict('Invalid confirmation.')
            if d['result']: return json.loads(d['result'])
            c.execute('BEGIN IMMEDIATE')
            d=c.execute('SELECT * FROM draft WHERE id=?',(draft_id,)).fetchone()
            if not d or not isinstance(token,str) or not hmac.compare_digest(token.encode(),d['token'].encode()): raise Conflict('Invalid confirmation.')
            if d['result']: return json.loads(d['result'])
            if d['expires']<time.time(): raise Conflict('Draft expired; prepare again.')
            current, versions = self._preview(c, preview, json.loads(d['request']))
            if not self._matches_versions(c, draft_id, versions) or current != json.loads(d['preview']): raise Conflict('Business state changed; prepare and confirm a new draft.')
            if current['issues']: raise Conflict('; '.join(current['issues']))
            for p in current['items']: c.execute('UPDATE product SET stock=? WHERE id=?',(p['remaining'],p['product_id']))
            if current['credit'] and current['customer_id']: c.execute('UPDATE customer SET balance=? WHERE id=?',(current['new_balance'],current['customer_id']))
            events=[]
            for p in current['items']:
                if p['remaining']<=p['threshold']:
                    event={'event_id':f"{draft_id}:{p['product_id']}",'type':'reorder_draft','product_id':p['product_id'],'product':p['name'],'remaining':p['remaining'],'suggested_quantity':max(p['threshold']*2-p['remaining'],1),'status':'awaiting_owner_review'}
                    c.execute('INSERT INTO outbox VALUES(?,?)',(event['event_id'],json.dumps(event))); events.append(event)
            result={'transaction_id':draft_id,'status':'committed','sale':current,'events':events,'execution_ms':round((time.perf_counter()-start)*1000,2)}
            c.execute('INSERT INTO sale VALUES(?,?,?)',(draft_id,json.dumps(result),time.time())); c.execute('UPDATE draft SET result=? WHERE id=?',(json.dumps(result),draft_id))
            c.execute('DELETE FROM draft_versions WHERE id=?', (draft_id,))
        return result
    @observed('approval','cancel')
    def cancel(self,draft_id,token):
        with closing(self.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            d=c.execute('SELECT * FROM draft WHERE id=?',(draft_id,)).fetchone()
            if not d or not isinstance(token,str) or not hmac.compare_digest(token.encode(),d['token'].encode()): raise Conflict('Invalid draft confirmation.')
            if d['result']: raise Conflict('Already committed.')
            c.execute('DELETE FROM draft WHERE id=?',(draft_id,))
            c.execute('DELETE FROM draft_versions WHERE id=?', (draft_id,))
        return {'status':'cancelled'}
    @observed('approval','movement')
    def movement(self,kind,entity_id,amount,request_id,approved):
        if approved is not True: raise Conflict('Explicit confirmation required.')
        integer(amount,1)
        try: uuid.UUID(request_id)
        except (ValueError,TypeError,AttributeError): raise Conflict('Invalid request ID.')
        request=json.dumps({'kind':kind,'entity_id':entity_id,'amount':amount},sort_keys=True)
        with closing(self.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            previous=c.execute('SELECT * FROM movement WHERE id=?',(request_id,)).fetchone()
            if previous:
                if previous['request']!=request: raise Conflict('Request ID already used for another operation.')
                return json.loads(previous['payload'])
            if kind=='repayment':
                row=c.execute('SELECT * FROM customer WHERE id=?',(entity_id,)).fetchone()
                if not row or amount>row['balance']: raise Conflict('Unknown customer or repayment exceeds balance.')
                new=row['balance']-amount; c.execute('UPDATE customer SET balance=? WHERE id=?',(new,entity_id))
            elif kind=='restock':
                row=c.execute('SELECT * FROM product WHERE id=?',(entity_id,)).fetchone()
                if not row: raise Conflict('Unknown product.')
                new=integer(row['stock']+amount); c.execute('UPDATE product SET stock=? WHERE id=?',(new,entity_id))
            else: raise Conflict('Unsupported operation.')
            result={'id':request_id,'kind':kind,'entity_id':entity_id,'amount':amount,'new_value':new,'status':'committed'}
            c.execute('INSERT INTO movement VALUES(?,?,?,?,?)',(request_id,kind,request,json.dumps(result),time.time()))
            return result
    def record_telemetry(self,payload):
        with closing(self.connect()) as c,c: c.execute('INSERT INTO telemetry VALUES(?,?,?)',(str(uuid.uuid4()),json.dumps(payload),time.time()))
    def telemetry(self):
        with closing(self.connect()) as c: return [json.loads(x[0]) for x in c.execute('SELECT payload FROM telemetry ORDER BY created DESC LIMIT 100')]

    @observed('database','prepare_action')
    def prepare_action(self,kind,entity_id,amount):
        token=secrets.token_urlsafe(32);did=str(uuid.uuid4())
        with closing(self.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            p, versions = self._preview(c, action_preview, kind, entity_id, amount)
            request = {'kind':kind,'entity_id':p['entity_id'],'amount':amount}
            c.execute('INSERT INTO action_draft VALUES(?,?,?,?,?,?,NULL)',
                      (did,json.dumps(request),json.dumps(p),hashlib.sha256(token.encode()).hexdigest(),
                       time.time()+600,'pending'))
            c.execute('INSERT INTO draft_versions VALUES(?,?)', (did, json.dumps(versions)))
        return {'kind':'movement','draft_id':did,'confirmation_token':token,'preview':p}
    def _action_auth(self,row,token):
        if not row or not isinstance(token,str) or not hmac.compare_digest(row['token_hash'],hashlib.sha256(token.encode()).hexdigest()):raise Conflict('Invalid confirmation.')
    @observed('approval','commit_action')
    def commit_action(self,did,approved,token):
        if approved is not True:raise Conflict('Explicit confirmation required.')
        with closing(self.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE');d=c.execute('SELECT * FROM action_draft WHERE id=?',(did,)).fetchone();self._action_auth(d,token)
            if d['result']:return json.loads(d['result'])
            if d['status']!='pending' or d['expires']<time.time():raise Conflict('Draft expired or discarded.')
            req=json.loads(d['request']);old=json.loads(d['preview'])
            p, versions = self._preview(c, action_preview, req['kind'], req['entity_id'], req['amount'])
            if not self._matches_versions(c, did, versions) or p!=old or not p['can_confirm']:raise Conflict('State changed or invalid; prepare again.')
            kind=req['kind'];entity=req['entity_id']
            if kind=='repayment':c.execute('UPDATE customer SET balance=? WHERE id=?',(p['new_value'],entity))
            else:c.execute('UPDATE product SET stock=? WHERE id=?',(p['new_value'],entity))
            result={'id':did,'kind':kind,'entity_id':entity,'amount':req['amount'],'new_value':p['new_value'],'status':'committed'}
            c.execute('INSERT INTO movement VALUES(?,?,?,?,?)',(did,kind,json.dumps(req,sort_keys=True),json.dumps(result),time.time()))
            c.execute("UPDATE action_draft SET status='committed',result=? WHERE id=?",(json.dumps(result),did))
            c.execute('DELETE FROM draft_versions WHERE id=?', (did,))
        return result
    @observed('approval','cancel_action')
    def cancel_action(self,did,token):
        with closing(self.connect()) as c,c:
            c.execute('BEGIN IMMEDIATE');d=c.execute('SELECT * FROM action_draft WHERE id=?',(did,)).fetchone();self._action_auth(d,token)
            if d['status']=='committed':raise Conflict('Already committed.')
            c.execute("UPDATE action_draft SET status='cancelled' WHERE id=?",(did,))
            c.execute('DELETE FROM draft_versions WHERE id=?', (did,))
        return {'status':'cancelled'}
    def load_agent_context(self):
        with closing(self.connect()) as c:
            row=c.execute("SELECT payload FROM agent_context WHERE id='local'").fetchone()
            data=json.loads(row['payload']) if row else {};return data.get('value',{}) if data.get('expires',0)>time.time() else {}
    def save_agent_context(self,payload):
        with closing(self.connect()) as c,c:c.execute("INSERT OR REPLACE INTO agent_context VALUES('local',?)",(json.dumps({'value':payload,'expires':time.time()+7*86400}),))
    def clear_agent_context(self):
        with closing(self.connect()) as c,c:c.execute("DELETE FROM agent_context WHERE id='local'")
    def record_workflow(self,payload):
        with closing(self.connect()) as c,c:c.execute('INSERT OR REPLACE INTO workflow VALUES(?,?,?)',(payload['workflow_id'],json.dumps(payload),time.time()))
    def workflows(self):
        with closing(self.connect()) as c:return [json.loads(x[0]) for x in c.execute('SELECT payload FROM workflow ORDER BY created DESC LIMIT 50')]

    def save_briefing(self,payload):
        with closing(self.connect()) as c,c:c.execute("INSERT OR REPLACE INTO briefing VALUES('latest',?,?)",(json.dumps(payload),time.time()))
    def latest_briefing(self):
        with closing(self.connect()) as c:
            row=c.execute("SELECT payload FROM briefing WHERE id='latest'").fetchone()
            return json.loads(row['payload']) if row else None

PRODUCT_EDITS = ('name', 'price', 'threshold', 'display_unit', 'pack_size')
_UNIT_FAMILY = ('That unit does not fit this product: weight uses kg or g, volume uses l or ml, '
                'counted goods use pcs, packet or box.')


def product_display(unit, display_unit, pack_size):
    """Validated (display_unit, pack_size); the display unit must belong to the stored unit's family."""
    if pack_size is not None and not isinstance(pack_size, str):
        raise Conflict('Pack size is short text such as 100 g or 1 L (up to 20 characters).')
    display = units.default_display(unit) if display_unit in (None, '') else display_unit
    try:
        if not isinstance(display, str) or units.base_unit(display) != unit:
            raise Conflict(_UNIT_FAMILY)
        return display, units.clean_pack_size(pack_size)
    except Conflict:
        raise
    except ValueError as e:
        raise Conflict(str(e)) from None


def new_product(n, unit, price, stock, threshold, display_unit=None, pack_size=''):
    """Shared add-product policy for both stores."""
    n = name(n if isinstance(n, str) else '')
    if unit not in ('g', 'ml', 'unit'): raise Conflict('Unit must be g, ml or unit.')
    for x in (price, stock, threshold): integer(x)
    if price == 0: raise Conflict('Price must be positive.')
    display, pack = product_display(unit, display_unit, pack_size)
    return {'id': str(uuid.uuid4()), 'name': n, 'unit': unit, 'price': price, 'stock': stock, 'threshold': threshold,
            'basis': 1 if unit == 'unit' else 1000, 'display_unit': display, 'pack_size': pack}


def product_changes(row, changes):
    """Shared edit policy: a validated subset of name, price, threshold, display_unit and pack_size.
    Stock and the stored unit never change here (stock moves only through Receive stock)."""
    if not isinstance(changes, dict) or not changes or any(key not in PRODUCT_EDITS for key in changes):
        raise Conflict('Edit only the name, price, unit, pack size or low-stock threshold.')
    edit = {}
    if 'name' in changes:
        edit['name'] = name(changes['name'] if isinstance(changes['name'], str) else '')
    if 'price' in changes:
        edit['price'] = integer(changes['price'], 1)
    if 'threshold' in changes:
        edit['threshold'] = integer(changes['threshold'])
    if 'display_unit' in changes or 'pack_size' in changes:
        display, pack = product_display(row['unit'], changes.get('display_unit', units.display_of(row)),
                                        changes.get('pack_size', row.get('pack_size') or ''))
        if 'display_unit' in changes: edit['display_unit'] = display
        if 'pack_size' in changes: edit['pack_size'] = pack
    return edit


def action_preview(read,kind,entity_id,amount):
    amount=integer(amount,1)
    if kind not in ('repayment','restock'):raise Conflict('Unsupported operation.')
    entity_id=record_id(entity_id)
    row=read('customers' if kind=='repayment' else 'products',entity_id)
    if not row:raise Conflict('Unknown record.')
    before=row['balance'] if kind=='repayment' else row['stock']
    after=before-amount if kind=='repayment' else before+amount
    issues=[]
    if after<0:issues.append('Repayment exceeds outstanding balance.')
    if after>10**12:issues.append('Stock exceeds allowed limit.')
    return {'kind':kind,'entity_id':entity_id,'name':row['name'],'unit':'paise' if kind=='repayment' else row['unit'],'amount':amount,'prior_value':before,'new_value':after,'issues':issues,'warnings':[],'can_confirm':not issues}

def sale_inputs(req):
    cid=record_id(req['customer_id']) if req.get('customer_id') else None
    quantities={}
    if not isinstance(req.get('items'),list) or not 1<=len(req['items'])<=100: raise Conflict('Choose 1–100 line items.')
    for item in req['items']:
        q=integer(item['quantity'],1); pid=record_id(item['product_id'])
        quantities[pid]=integer(quantities.get(pid,0)+q,1)
    return cid, quantities


def preview(read, req):
    return price_sale(read, req, *sale_inputs(req))


def price_sale(read, req, cid, quantities):
    customer = read('customers', cid) if cid else None
    if cid and not customer:
        raise Conflict('Unknown customer: clarify first.')
    rows=[]; total=0; issues=[]
    for pid,q in sorted(quantities.items()):
        p=read('products',pid)
        if not p: raise Conflict('Unknown product: clarify first.')
        amount=(p['price']*q+p['basis']//2)//p['basis']; total=integer(total+amount)
        if q>p['stock']: issues.append(f"Insufficient stock: {p['name']}")
        rows.append({'product_id':pid,'name':p['name'],'unit':p['unit'],'quantity':q,'price':p['price'],'basis':p['basis'],'available':p['stock'],'amount':amount,'remaining':p['stock']-q,'threshold':p['threshold']})
    cash=total if req.get('cash_paise') is None else integer(req['cash_paise'])
    if cash>total: raise Conflict('Cash allocation exceeds total.')
    credit=total-cash; balance=(customer['balance'] if customer else 0)+credit
    if credit and not customer: issues.append('Select a customer for credit.')
    # A credit limit is advisory: 0 means no limit, and exceeding a positive limit
    # warns the owner without blocking approval.
    warnings=[]
    if customer and customer['credit_limit']>0 and balance>customer['credit_limit']:
        warnings.append(f"Over credit limit by {rupees(balance-customer['credit_limit'])}")
    return {'customer_id':cid,'customer':customer['name'] if customer else 'Walk-in','items':rows,'total':total,'cash':cash,'credit':credit,'prior_balance':customer['balance'] if customer else 0,'new_balance':balance,'credit_limit':customer['credit_limit'] if customer else 0,'issues':issues,'warnings':warnings,'can_confirm':not issues}


def rupees(paise):
    return f"₹{paise//100}.{paise%100:02d}"


def customer_public(row):
    public = {key: row[key] for key in ('id', 'name', 'balance', 'credit_limit')}
    # Phone is optional: present only when the owner saved one (old records have none).
    phone = row['phone'] if 'phone' in row.keys() else ''
    if phone:
        public['phone'] = phone
    return public


CUSTOMER_FIELDS = ('name', 'phone', 'credit_limit')
_PHONE = re.compile(r'[0-9+\- ]{1,20}')
PHONE_RULE = 'Phone may use digits, +, spaces and - (up to 20).'


def customer_changes(changes):
    """Validate an owner's customer edit (shared by both stores). Phone '' clears it."""
    if not isinstance(changes, dict) or not changes or set(changes) - set(CUSTOMER_FIELDS):
        raise Conflict('Change the name, phone or credit limit.')
    clean = {}
    if 'name' in changes:
        if not isinstance(changes['name'], str):
            raise Conflict('Name must contain 1–120 characters.')
        clean['name'] = name(changes['name'])
    if 'phone' in changes:
        phone = changes['phone']
        if not isinstance(phone, str):
            raise Conflict(PHONE_RULE)
        phone = ' '.join(phone.split())
        if phone and (not _PHONE.fullmatch(phone) or not any(ch.isdigit() for ch in phone)):
            raise Conflict(PHONE_RULE)
        clean['phone'] = phone
    if 'credit_limit' in changes:
        clean['credit_limit'] = integer(changes['credit_limit'])
    return clean


def deletable(row):
    """Shared delete rule: only a customer who owes nothing can be removed."""
    if row is None:
        raise Conflict('Unknown customer.')
    if row['balance'] != 0:
        raise Conflict(f"Collect or clear the {rupees(row['balance'])} balance before deleting")


def migrate_customer_phone(c):
    # Optional phone (2026-12); older databases gain the column with an empty default.
    if 'phone' not in {row[1] for row in c.execute('PRAGMA table_info(customer)')}:
        c.execute("ALTER TABLE customer ADD COLUMN phone TEXT NOT NULL DEFAULT ''")


def iso_time(seconds):
    return dt.datetime.fromtimestamp(seconds, dt.timezone.utc).isoformat()


def quantity_label(quantity, unit, display=None):
    """Human quantity; display is the product's display unit (old products: kg / L / pcs)."""
    return units.quantity_label(quantity, unit, display)


def sale_summary(items):
    return ', '.join(f"{item['name']} {quantity_label(item['quantity'], item['unit'], item.get('display_unit'))}"
                     for item in items)


def ledger_entries(sales, movements, limit=100):
    """Merge (receipt, epoch seconds) and (movement payload, epoch seconds) rows, newest first."""
    rows = []
    for receipt, created in sales:
        sale = receipt['sale']
        rows.append((created, {'kind': 'sale', 'sale_id': receipt['transaction_id'], 'total': sale['total'],
                               'cash': sale['cash'], 'credit': sale['credit'],
                               'summary': sale_summary(sale['items']), 'voided': bool(receipt.get('voided_at'))}))
    for movement, created in movements:
        if movement.get('kind') == 'repayment':
            rows.append((created, {'kind': 'repayment', 'sale_id': None, 'total': movement['amount'], 'cash': 0,
                                   'credit': movement['amount'], 'summary': 'Payment received', 'voided': False}))
        elif movement.get('kind') == 'void':
            rows.append((created, {'kind': 'void', 'sale_id': movement['sale_id'], 'total': movement['total'],
                                   'cash': movement['cash'], 'credit': movement['credit_reversed'],
                                   'summary': 'Undo: ' + movement['reason'], 'voided': False}))
    rows.sort(key=lambda row: row[0], reverse=True)
    return [{'at': iso_time(created), **entry} for created, entry in rows[:limit]]


def void_inputs(reason, request_id):
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 200:
        raise Conflict('Give a reason of 1–200 characters.')
    if not isinstance(request_id, str) or not 1 <= len(request_id) <= 64 or not request_id.strip():
        raise Conflict('Invalid request ID.')
    return reason.strip(), request_id


def void_plan(receipt, products, customer):
    """Shared undo policy: restore every sale line and reverse the sale's credit."""
    sale = receipt['sale']
    stock, restored = {}, []
    for item in sale['items']:
        product = products.get(item['product_id'])
        if product is None:
            raise Conflict('A product in this sale no longer exists.')
        stock[product['id']] = integer(stock.get(product['id'], product['stock']) + item['quantity'])
        restored.append({'product_id': item['product_id'], 'name': item['name'],
                         'quantity': item['quantity'], 'unit': item['unit']})
    credit = sale['credit'] if sale.get('customer_id') else 0
    new_balance = None
    if credit:
        if customer is None:
            raise Conflict('The customer for this sale no longer exists.')
        if customer['balance'] < credit:
            # The guard is the current balance, not this sale's own repayments, so say exactly that.
            raise Conflict("Can't undo: this would make the customer's balance negative "
                           '(payments already recorded).')
        new_balance = customer['balance'] - credit
    return {'stock': stock, 'restored': restored, 'credit_reversed': credit, 'new_balance': new_balance}


def void_record(receipt, plan, reason, request_id, actor, voided_at, key):
    sale = receipt['sale']
    return {'id': key, 'kind': 'void', 'sale_id': receipt['transaction_id'],
            'entity_id': sale.get('customer_id'), 'customer': sale['customer'], 'amount': sale['total'],
            'total': sale['total'], 'cash': sale['cash'], 'credit_reversed': plan['credit_reversed'],
            'restored': plan['restored'], 'reason': reason, 'request_id': request_id,
            'voided_by': actor, 'voided_at': voided_at, 'status': 'committed'}


def void_marks(record):
    return {'voided_at': record['voided_at'], 'void_reason': record['reason'], 'voided_by': record['voided_by']}


def void_result(record):
    return {'sale_id': record['sale_id'], 'voided': True, 'restored': record['restored'],
            'credit_reversed': record['credit_reversed']}


def void_replay(record, sale_id):
    if record.get('sale_id') != sale_id:
        raise Conflict('Request ID already used for another operation.')
    return void_result(record)
