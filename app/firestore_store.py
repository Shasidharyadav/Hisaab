from app.observability import observed
"""Tenant-scoped Firestore implementation. All financial mutations use transactions."""
import datetime as dt, hashlib, hmac, json, secrets, time, uuid
from google.api_core.exceptions import Aborted
from google.cloud import firestore
from app.core import Conflict, TransactionBusy, integer, name, sale_inputs, price_sale, action_preview, record_id as uid, versioned_preview

ZERO={'sale_count':0,'total_sales':0,'cash_sales':0,'credit_sales':0,'repayments':0,'outstanding':0,'product_count':0,'customer_count':0}
def digest(value): return hashlib.sha256(value.encode()).hexdigest()
def now(): return dt.datetime.now(dt.timezone.utc)
def get(ref,tx=None):
    s=ref.get(transaction=tx,timeout=8)
    return s.to_dict() if s.exists else None

def get_pair(tx, first, second):
    """Two authoritative documents in one transaction RPC; order is not guaranteed."""
    by_path = {s.reference.path: s.to_dict() for s in tx.get_all([first, second], timeout=8) if s.exists}
    return by_path.get(first.path), by_path.get(second.path)

class FirestoreStore:
    def __init__(self,db,shop_id,actor,*,role="owner"):
        self.db=db; self.shop=db.collection('shops').document(uid(shop_id)); self.actor=actor;self.role=role
    def col(self,kind): return self.shop.collection(kind)
    def ref(self,kind,id): return self.col(kind).document(uid(id))
    def totals(self): return self.col('meta').document('totals')
    def tx(self, fn):
        try:
            return firestore.transactional(fn)(self.db.transaction(max_attempts=5))
        except Aborted as exc:
            raise TransactionBusy() from exc
        except ValueError as exc:
            # The Firestore SDK wraps exhausted commit attempts in a ValueError.
            if isinstance(exc.__cause__, Aborted):
                raise TransactionBusy() from exc
            raise
    def read(self,kind,id,tx=None): return get(self.ref(kind,id),tx)
    def _preview(self, tx, calculate, *args):
        def read(kind, entity_id):
            snapshot = self.ref(kind, entity_id).get(transaction=tx, timeout=8)
            return snapshot.to_dict(), snapshot.update_time

        return versioned_preview(read, calculate, *args)
    def _sale_preview(self, tx, req):
        customer_id, quantities = sale_inputs(req)
        refs = [self.ref('products', product_id) for product_id in quantities]
        if customer_id:
            refs.append(self.ref('customers', customer_id))
        # Use one transactional batch for authoritative versions and prices.
        snapshots = {snapshot.reference.path: snapshot for snapshot in tx.get_all(refs, timeout=8)}

        def read(kind, entity_id):
            snapshot = snapshots.get(self.ref(kind, entity_id).path)
            if snapshot is None or not snapshot.exists:
                return None, None
            return snapshot.to_dict(), snapshot.update_time

        return versioned_preview(read, price_sale, req, customer_id, quantities)

    def add_product(self,n,unit,price,stock,threshold):
        n=name(n)
        if unit not in ('g','ml','unit'): raise Conflict('Invalid stock unit.')
        for x in (price,stock,threshold): integer(x)
        if price==0: raise Conflict('Price must be positive.')
        p={'id':str(uuid.uuid4()),'name':n,'unit':unit,'price':price,'stock':stock,'threshold':threshold,'basis':1 if unit=='unit' else 1000}
        return self._add('products',p,'product_count')
    def add_customer(self,n,limit):
        p={'id':str(uuid.uuid4()),'name':name(n),'balance':0,'credit_limit':integer(limit)}
        return self._add('customers',p,'customer_count')
    def _add(self,kind,p,counter):
        unique=self.col('names').document(digest(kind+':'+p['name'].casefold())); ref=self.ref(kind,p['id'])
        def work(tx):
            if get(unique,tx): raise Conflict('Name already exists.')
            totals=get(self.totals(),tx) or ZERO.copy()
            if totals[counter]>=1000: raise Conflict('Prototype catalogue limit reached (1000 records per type).')
            totals[counter]+=1
            tx.create(unique,{'id':p['id']});tx.create(ref,p);tx.set(self.totals(),totals)
            return p
        return self.tx(work)
    def catalogue(self, kind):
        return [snap.to_dict() for snap in self.col(kind).order_by('name').limit(1000).stream(timeout=8)]

    def find_exact_name(self, kind, folded_name):
        entry = get(self.col('names').document(digest(kind + ':' + folded_name)))
        if entry:
            row = self.read(kind, entry['id'])
            if row and row['name'].casefold() == folded_name:
                return row
        return None

    def recent(self, kind, limit=100):
        collection = {'sales': 'sales', 'events': 'outbox', 'movements': 'movements'}[kind]
        query = self.col(collection).order_by('created', direction=firestore.Query.DESCENDING)
        return [snap.to_dict()['payload'] for snap in query.limit(min(integer(limit, 1), 100)).stream(timeout=8)]

    def low_stock(self):
        return [product for product in self.catalogue('products') if product['stock'] <= product['threshold']]

    @observed('database','snapshot')
    def snapshot(self):
        return {**{kind: self.catalogue(kind) for kind in ('products', 'customers')},
                **{kind: self.recent(kind) for kind in ('sales', 'events', 'movements')}}

    def coherent_dashboard(self):
        # One read-only transaction keeps the dashboard rows and totals at one read time.
        def read_snapshot(tx):
            state={}
            for kind in ('products','customers'):
                state[kind]=[s.to_dict() for s in self.col(kind).order_by('name').limit(1000).stream(transaction=tx,timeout=8)]
            for kind,collection in (('sales','sales'),('events','outbox'),('movements','movements')):
                query=self.col(collection).order_by('created',direction=firestore.Query.DESCENDING).limit(100)
                state[kind]=[s.to_dict()['payload'] for s in query.stream(transaction=tx,timeout=8)]
            totals=get(self.totals(),tx) or ZERO.copy()
            summary={**totals,'low_stock':[p for p in state['products'] if p['stock']<=p['threshold']]}
            return {'state':state,'summary':summary}
        try:
            return firestore.transactional(read_snapshot)(self.db.transaction(read_only=True,max_attempts=5))
        except Aborted as exc:
            raise TransactionBusy() from exc

    @observed('database','summary')
    def summary(self, *, include_low_stock=True):
        totals = get(self.totals()) or ZERO.copy()
        return {**totals, 'low_stock': self.low_stock()} if include_low_stock else totals

    @observed('database','prepare')
    def prepare(self,req):
        did=str(uuid.uuid4());token=secrets.token_urlsafe(32);start=time.perf_counter()
        def work(tx):
            p, versions = self._sale_preview(tx, req)
            tx.create(self.ref('drafts',did),{'request':req,'preview':p,'versions':versions,'actor':self.actor,'token_hash':digest(token),'expires':now()+dt.timedelta(minutes=10),'delete_at':now()+dt.timedelta(days=1),'status':'pending'})
            return p
        p=self.tx(work)
        return {'draft_id':did,'confirmation_token':token,'preview':p,'prepare_ms':round((time.perf_counter()-start)*1000,2)}
    def _authorized(self,d,token):
        if not d or d['actor']!=self.actor or not isinstance(token,str) or not hmac.compare_digest(d['token_hash'],digest(token)): raise Conflict('Invalid confirmation.')
    @observed('approval','commit')
    def commit(self,draft_id,approved,token):
        if approved is not True: raise Conflict('Explicit confirmation required.')
        dr=self.ref('drafts',draft_id); sr=self.ref('sales',draft_id);start=time.perf_counter()
        def work(tx):
            d, old_sale = get_pair(tx, dr, sr)
            if old_sale:
                self._authorized(old_sale,token)
                return old_sale['payload']
            self._authorized(d,token)
            if d['status']!='pending' or d['expires']<now(): raise Conflict('Draft expired or discarded.')
            p, versions = self._sale_preview(tx, d['request'])
            if versions != d.get('versions') or p!=d['preview']: raise Conflict('Business state changed; prepare again.')
            if p['issues']: raise Conflict('; '.join(p['issues']))
            totals=get(self.totals(),tx) or ZERO.copy()
            for k,v in [('sale_count',1),('total_sales',p['total']),('cash_sales',p['cash']),('credit_sales',p['credit']),('outstanding',p['credit'])]: totals[k]=integer(totals[k]+v)
            events=[]
            for item in p['items']:
                tx.update(self.ref('products',item['product_id']),{'stock':item['remaining']})
                if item['remaining']<=item['threshold']:
                    event={'event_id':draft_id+':'+item['product_id'],'type':'reorder_draft','product_id':item['product_id'],'product':item['name'],'remaining':item['remaining'],'suggested_quantity':max(item['threshold']*2-item['remaining'],1),'status':'awaiting_owner_review'}
                    tx.create(self.col('outbox').document(digest(event['event_id'])),{'payload':event,'created':firestore.SERVER_TIMESTAMP});events.append(event)
            if p['credit'] and p['customer_id']: tx.update(self.ref('customers',p['customer_id']),{'balance':p['new_balance']})
            result={'transaction_id':draft_id,'status':'committed','sale':p,'events':events,'execution_ms':round((time.perf_counter()-start)*1000,2)}
            tx.create(sr,{'payload':result,'actor':self.actor,'token_hash':d['token_hash'],'created':firestore.SERVER_TIMESTAMP})
            tx.update(dr,{'status':'committed'});tx.set(self.totals(),totals)
            return result
        return self.tx(work)
    @observed('approval','cancel')
    def cancel(self,draft_id,token):
        ref=self.ref('drafts',draft_id)
        def work(tx):
            d=get(ref,tx);self._authorized(d,token)
            if d['status']=='committed': raise Conflict('Already committed.')
            tx.update(ref,{'status':'cancelled'})
            return {'status':'cancelled'}
        return self.tx(work)
    @observed('approval','movement')
    def movement(self,kind,entity_id,amount,request_id,approved):
        if approved is not True: raise Conflict('Explicit confirmation required.')
        integer(amount,1); rid=uid(request_id); entity_id=uid(entity_id)
        if kind not in ('repayment','restock'): raise Conflict('Unsupported operation.')
        request={'kind':kind,'entity_id':entity_id,'amount':amount}
        mr=self.ref('movements',rid); target=self.ref('customers' if kind=='repayment' else 'products',entity_id)
        def work(tx):
            previous=get(mr,tx)
            if previous:
                if previous['request']!=request or previous['actor']!=self.actor: raise Conflict('Request ID already used.')
                return previous['payload']
            row=get(target,tx)
            if not row: raise Conflict('Unknown record.')
            totals=None
            if kind=='repayment':
                if amount>row['balance']: raise Conflict('Repayment exceeds outstanding balance.')
                totals=get(self.totals(),tx) or ZERO.copy()
                new=row['balance']-amount;field='balance'
                totals['repayments']=integer(totals['repayments']+amount);totals['outstanding']=integer(totals['outstanding']-amount)
            else: new=integer(row['stock']+amount);field='stock'
            result={'id':rid,'kind':kind,'entity_id':entity_id,'amount':amount,'new_value':new,'status':'committed'}
            tx.update(target,{field:new});tx.create(mr,{'request':request,'payload':result,'actor':self.actor,'created':firestore.SERVER_TIMESTAMP})
            if totals is not None:
                tx.set(self.totals(),totals)
            return result
        return self.tx(work)
    def record_telemetry(self,payload):
        self.col('telemetry').document().create({'payload':payload,'created':firestore.SERVER_TIMESTAMP,'delete_at':now()+dt.timedelta(days=30)})
    def telemetry(self):
        return [s.to_dict()['payload'] for s in self.col('telemetry').order_by('created',direction=firestore.Query.DESCENDING).limit(100).stream()]
    @observed('database','consume_ai_quota')
    def consume_ai_quota(self,kind,limit):
        key=now().strftime('%Y%m%d')+'-'+kind
        ref=self.col('quota').document(key)
        def work(tx):
            count=(get(ref,tx) or {}).get('count',0)
            if count>=limit: raise Conflict('Daily AI quota reached for this shop.')
            tx.set(ref,{'count':count+1,'delete_at':now()+dt.timedelta(days=3)})
        self.tx(work)

    @observed('database','prepare_action')
    def prepare_action(self,kind,entity_id,amount):
        did=str(uuid.uuid4());token=secrets.token_urlsafe(32);req={'kind':kind,'entity_id':uid(entity_id),'amount':integer(amount,1)}
        def work(tx):
            p, versions = self._preview(tx, action_preview, req['kind'], req['entity_id'], req['amount'])
            tx.create(self.ref('action_drafts',did),{'request':req,'preview':p,'versions':versions,'actor':self.actor,'token_hash':digest(token),'expires':now()+dt.timedelta(minutes=10),'delete_at':now()+dt.timedelta(days=1),'status':'pending'})
            return p
        p=self.tx(work)
        return {'kind':'movement','draft_id':did,'confirmation_token':token,'preview':p}
    @observed('approval','commit_action')
    def commit_action(self,did,approved,token):
        if approved is not True:raise Conflict('Explicit confirmation required.')
        dr=self.ref('action_drafts',did);mr=self.ref('movements',did)
        def work(tx):
            d, m = get_pair(tx, dr, mr)
            if m:
                if 'token_hash' not in m:raise Conflict('Invalid action confirmation.')
                self._authorized(m,token);return m['payload']
            self._authorized(d,token)
            if d['status']!='pending' or d['expires']<now():raise Conflict('Draft expired or discarded.')
            req=d['request'];p, versions = self._preview(tx, action_preview, req['kind'], req['entity_id'], req['amount'])
            if versions != d.get('versions') or p!=d['preview'] or not p['can_confirm']:raise Conflict('State changed or invalid; prepare again.')
            kind=req['kind'];entity=req['entity_id'];amount=req['amount']
            totals=None
            if kind=='repayment':
                totals=get(self.totals(),tx) or ZERO.copy()
                target=self.ref('customers',entity);field='balance';totals['outstanding']=integer(totals['outstanding']-amount);totals['repayments']=integer(totals['repayments']+amount)
            else:target=self.ref('products',entity);field='stock'
            result={'id':did,'kind':kind,'entity_id':entity,'amount':amount,'new_value':p['new_value'],'status':'committed'}
            tx.update(target,{field:p['new_value']});tx.create(mr,{'request':req,'payload':result,'actor':self.actor,'token_hash':d['token_hash'],'created':firestore.SERVER_TIMESTAMP});tx.update(dr,{'status':'committed'})
            if totals is not None:
                tx.set(self.totals(),totals)
            return result
        return self.tx(work)
    @observed('approval','cancel_action')
    def cancel_action(self,did,token):
        ref=self.ref('action_drafts',did)
        def work(tx):
            d=get(ref,tx);self._authorized(d,token)
            if d['status']=='committed':raise Conflict('Already committed.')
            tx.update(ref,{'status':'cancelled'});return {'status':'cancelled'}
        return self.tx(work)
    def load_agent_context(self):
        d=get(self.col('agent_context').document(digest(self.actor)))
        return d['payload'] if d and d['expires']>now() else {}
    def save_agent_context(self,payload):
        self.col('agent_context').document(digest(self.actor)).set({'payload':payload,'expires':now()+dt.timedelta(days=7),'delete_at':now()+dt.timedelta(days=7)})
    def clear_agent_context(self):
        self.col('agent_context').document(digest(self.actor)).delete()
    def record_workflow(self,payload):
        self.col('workflows').document(uid(payload['workflow_id'])).set({'actor':self.actor,'payload':payload,'created':firestore.SERVER_TIMESTAMP,'delete_at':now()+dt.timedelta(days=30)})
    def workflows(self):
        return [s.to_dict()['payload'] for s in self.col('workflows').order_by('created',direction=firestore.Query.DESCENDING).limit(50).stream()]

    def save_briefing(self,payload):
        self.col('briefings').document('latest').set({'payload':payload,'created':firestore.SERVER_TIMESTAMP})
    def latest_briefing(self):
        row=get(self.col('briefings').document('latest'))
        return row['payload'] if row else None
    def claim_proactive_day(self):
        ref=self.col('quota').document(now().strftime('%Y%m%d')+'-proactive')
        def work(tx):
            if get(ref,tx):return False
            tx.create(ref,{'count':1,'delete_at':now()+dt.timedelta(days=3)});return True
        return self.tx(work)
