"""Local deterministic sale engine. Currency is integer paise; quantities are integer grams/ml."""
import json, sqlite3, uuid, time
from contextlib import closing

class Conflict(ValueError): pass
class Store:
    def __init__(self, path):
        self.path = str(path)
        with closing(self.connect()) as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS product(id TEXT PRIMARY KEY, name TEXT, unit TEXT, price INTEGER, stock INTEGER, threshold INTEGER);
            CREATE TABLE IF NOT EXISTS customer(id TEXT PRIMARY KEY, name TEXT, balance INTEGER, credit_limit INTEGER);
            CREATE TABLE IF NOT EXISTS draft(id TEXT PRIMARY KEY, request TEXT, preview TEXT, result TEXT);
            CREATE TABLE IF NOT EXISTS sale(id TEXT PRIMARY KEY, payload TEXT, created REAL);
            CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY, payload TEXT);
            INSERT OR IGNORE INTO product VALUES ('atta','Atta','g',5000,5000,3500),('milk','Milk','ml',5000,3000,2500);
            INSERT OR IGNORE INTO customer VALUES ('ramesh','Ramesh',95000,100000);'''); c.commit()
    def connect(self):
        c=sqlite3.connect(self.path, timeout=10); c.row_factory=sqlite3.Row; return c
    def snapshot(self):
        with closing(self.connect()) as c:
            return {'products':[dict(x) for x in c.execute('SELECT * FROM product')], 'customers':[dict(x) for x in c.execute('SELECT * FROM customer')], 'sales':[json.loads(x['payload']) for x in c.execute('SELECT * FROM sale ORDER BY created DESC')], 'events':[json.loads(x['payload']) for x in c.execute('SELECT * FROM outbox')]}
    def _preview(self,c,req):
        customer=c.execute('SELECT * FROM customer WHERE id=?',(req['customer_id'],)).fetchone()
        if not customer: raise Conflict('Unknown customer: clarify first.')
        quantities={}
        for item in req['items']:
            q=item['quantity']
            if type(q) is not int or q<=0: raise Conflict('Quantity must be a positive integer in grams/ml.')
            quantities[item['product_id']]=quantities.get(item['product_id'],0)+q
        if not quantities: raise Conflict('No items.')
        rows=[]; total=0; issues=[]
        for pid,q in sorted(quantities.items()):
            p=c.execute('SELECT * FROM product WHERE id=?',(pid,)).fetchone()
            if not p: raise Conflict('Unknown product: clarify first.')
            amount=(p['price']*q+500)//1000; total+=amount
            if q>p['stock']: issues.append(f"Insufficient stock: {p['name']}")
            rows.append({'product_id':pid,'name':p['name'],'unit':p['unit'],'quantity':q,'price_per_1000':p['price'],'available':p['stock'],'amount':amount,'remaining':p['stock']-q,'threshold':p['threshold']})
        cash=req['cash_paise']
        if type(cash) is not int or cash<0 or cash>total: raise Conflict('Invalid cash allocation.')
        credit=total-cash; balance=customer['balance']+credit
        if balance>customer['credit_limit']: issues.append('Credit limit exceeded')
        return {'customer_id':customer['id'],'customer':customer['name'],'items':rows,'total':total,'cash':cash,'credit':credit,'prior_balance':customer['balance'],'new_balance':balance,'credit_limit':customer['credit_limit'],'issues':issues,'can_confirm':not issues}
    def prepare(self,req):
        start=time.perf_counter()
        with closing(self.connect()) as c, c:
            c.execute('BEGIN IMMEDIATE'); preview=self._preview(c,req); draft_id=str(uuid.uuid4())
            c.execute('INSERT INTO draft VALUES(?,?,?,NULL)',(draft_id,json.dumps(req),json.dumps(preview)))
        return {'draft_id':draft_id,'preview':preview,'prepare_ms':round((time.perf_counter()-start)*1000,2)}
    def commit(self,draft_id,approved):
        if approved is not True: raise Conflict('Explicit confirmation required.')
        start=time.perf_counter()
        with closing(self.connect()) as c, c:
            c.execute('BEGIN IMMEDIATE')
            d=c.execute('SELECT * FROM draft WHERE id=?',(draft_id,)).fetchone()
            if not d: raise Conflict('Unknown draft.')
            if d['result']: return json.loads(d['result'])
            old=json.loads(d['preview']); current=self._preview(c,json.loads(d['request']))
            if current!=old: raise Conflict('Business state changed; prepare and confirm a new draft.')
            if current['issues']: raise Conflict('; '.join(current['issues']))
            for p in current['items']:
                c.execute('UPDATE product SET stock=? WHERE id=?',(p['remaining'],p['product_id']))
            c.execute('UPDATE customer SET balance=? WHERE id=?',(current['new_balance'],current['customer_id']))
            events=[]
            for p in current['items']:
                if p['remaining']<=p['threshold']:
                    event={'event_id':f"{draft_id}:{p['product_id']}",'type':'reorder_draft','product':p['name'],'remaining':p['remaining'],'status':'awaiting_owner_review'}
                    c.execute('INSERT INTO outbox VALUES(?,?)',(event['event_id'],json.dumps(event))); events.append(event)
            result={'transaction_id':draft_id,'status':'committed','sale':current,'events':events,'execution_ms':round((time.perf_counter()-start)*1000,2)}
            c.execute('INSERT INTO sale VALUES(?,?,?)',(draft_id,json.dumps(result),time.time())); c.execute('UPDATE draft SET result=? WHERE id=?',(json.dumps(result),draft_id))
        return result
