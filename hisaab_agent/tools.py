"""Single allow-listed business tool registry shared by voice, ADK and workflow planning.

No callable here commits a financial transaction. Each invocation is scoped by the
store selected by the authenticated gateway. Model-visible results omit secrets.
"""
from collections import Counter, defaultdict
import threading, time, uuid
from app.core import Conflict, integer
from app.observability import emit,span

DOMAINS={
 'sales':('Sales','Prepare bills and analyze recent sales. No discounts or returns without supported policy.'),
 'inventory':('Inventory','Inspect stock, check availability, prepare stock receipts.'),
 'credit':('Credit','Check limits and balances, prepare repayments.'),
 'finance':('Finance','Summarize recorded revenue, cash and credit; no invented costs or profits.'),
 'procurement':('Procurement','Generate review-only reorder recommendations.'),
 'customer':('Customer','Resolve customers and derive usual purchases from recent committed history.'),
 'document':('Document','Review extracted invoice fields against the actual catalogue; never invent a price.'),
 'insights':('Insights','Find observed business patterns and explain their limitations.'),
 'proactive':('Proactive','Identify stock, credit and operational issues for owner review.'),
}
class ToolRegistry:
    def __init__(self,store,channel='text',memory=None,max_calls=24,read_only=False,progress=None):
        self.progress=progress;self.store=store; self.channel=channel;self.memory=memory or {};self.max_calls=max_calls;self.read_only=read_only
        self.trace=[];self.draft=None;self.workflow_id=str(uuid.uuid4());self.lock=threading.RLock()
        self.calls=0;self.model_calls=0;self.semantic_used=False;self.unconfirmed_suggestions=set();self.agents=[];self.context={};self.functions=self._build()
    def emit(self,event):
        if self.progress:
            try:self.progress(event)
            except Exception:pass
    def reserve_model_call(self,agent):
        with self.lock:
            if self.model_calls>=12:raise Conflict('Shared model-call budget exhausted.')
            self.model_calls+=1;self.agents.append(str(agent));self.emit({'agent':str(agent),'status':'running'})
    def invoke(self,key,args):
        with self.lock:
            if key not in self.functions:return {'error':'Unknown tool'}
            if self.calls>=self.max_calls:return {'error':'Tool budget exhausted. Ask for a narrower request.'}
            self.calls+=1
            agent,fn=self.functions[key];start=time.perf_counter()
            try:
                if self.read_only and key.startswith('prepare_'):raise Conflict('Read-only workflow.')
                with span('tool.'+key):
                    result=fn(**args)
                status='error' if result.get('error') else 'ok'
            except Conflict as e:
                status='error';result={'error':str(e)[:300]}
            except (ValueError,TypeError,KeyError,OverflowError,AttributeError):
                status='error';result={'error':'Invalid tool arguments; clarify the request.'}
            self.trace.append({'step':self.calls,'agent':agent,'tool':key,'status':status,'elapsed_ms':round((time.perf_counter()-start)*1000,2)});self.emit(dict(self.trace[-1]))
            emit('agent_tool',operation=key,channel=self.channel,status=status,elapsed_ms=self.trace[-1]['elapsed_ms'])
            return result
    def _snapshot(self):return self.store.snapshot()
    def _find(self,kind,id):
        rows=self._snapshot()[kind]
        row=next((x for x in rows if x['id']==id),None)
        if not row:raise Conflict('Unknown record; resolve by name first.')
        return row
    def _search(self,kind,query):
        q=query.strip().casefold()
        if not q or len(q)>120:raise Conflict('Enter a short record name.')
        rows=self._snapshot()[kind]
        matches=[x for x in rows if q in x['name'].casefold()]
        exact=[x for x in matches if x['name'].casefold()==q]
        selected=exact or matches
        if len(selected)==1:self.context['last_'+('customer_id' if kind=='customers' else 'product_id')]=selected[0]['id']
        result={'matches':selected[:20],'count':len(selected),'ambiguous':len(selected)!=1}
        if not selected and kind=='products' and not self.semantic_used and hasattr(self.store,'col'):
            from hisaab_agent.cloud_services import enabled
            if enabled('SEMANTIC'):
                self.semantic_used=True
                try:
                    from hisaab_agent.semantic import suggestions
                    self.store.consume_ai_quota('semantic',20)
                    result['suggestions']=suggestions(self.store,query,rows)
                    self.unconfirmed_suggestions.update(p['id'] for p in result['suggestions'])
                    result['requires_clarification']=True
                except Exception:
                    result['suggestions_unavailable']=True
        return result
    def _replace_draft(self,d):
        if self.draft:
            try:
                if self.draft.get('kind')=='movement':self.store.cancel_action(self.draft['draft_id'],self.draft['confirmation_token'])
                else:self.store.cancel(self.draft['draft_id'],self.draft['confirmation_token'])
            except Conflict:
                # Do not return a second reviewable draft if the old one cannot be invalidated.
                try:
                    if d.get('kind')=='movement':self.store.cancel_action(d['draft_id'],d['confirmation_token'])
                    else:self.store.cancel(d['draft_id'],d['confirmation_token'])
                finally:raise Conflict('Previous draft changed; start a new workflow.')
        self.draft=d
        return {k:v for k,v in d.items() if k!='confirmation_token'}
    def _build(self):
        def search_products(query:str)->dict:
            """Resolve a product name to exact ID, unit, price and stock. Clarify multiple matches."""
            return self._search('products',query)
        def search_customers(query:str)->dict:
            """Resolve a customer name to exact ID and balance. Clarify multiple matches."""
            return self._search('customers',query)
        def get_product(product_id:str)->dict:
            """Read an exact product and its current stock and price."""
            p=self._find('products',product_id);self.context['last_product_id']=p['id'];return p
        def get_customer(customer_id:str)->dict:
            """Read an exact customer and current balance/limit."""
            c=self._find('customers',customer_id);self.context['last_customer_id']=c['id'];return c
        def check_stock(product_id:str,quantity:int)->dict:
            """Check requested quantity in the product's catalogue unit."""
            p=get_product(product_id);q=integer(quantity,1)
            return {'product_id':product_id,'unit':p['unit'],'requested':q,'available':p['stock'],'sufficient':p['stock']>=q}
        def check_credit(customer_id:str,credit_paise:int)->dict:
            """Evaluate a proposed credit amount in integer paise against the current balance and limit."""
            c=get_customer(customer_id);q=integer(credit_paise)
            return {'customer_id':customer_id,'balance':c['balance'],'limit':c['credit_limit'],'requested':q,'headroom':max(0,c['credit_limit']-c['balance']),'allowed':c['balance']+q<=c['credit_limit']}
        def prepare_sale(customer_id:str,items:list[dict],cash_paise:int|None=None)->dict:
            """Create a reviewable sale; items have exact product_id and positive integer quantity in g/ml/unit. Empty customer ID means walk-in; null cash means full cash."""
            if any(i.get('product_id') in self.unconfirmed_suggestions for i in items):raise Conflict('Ask the owner to confirm the suggested product in a new request.')
            d=self.store.prepare({'customer_id':customer_id or None,'items':items,'cash_paise':cash_paise})
            if customer_id:self.context['last_customer_id']=customer_id
            self.context['last_product_ids']=[x['product_id'] for x in d['preview']['items']][:12]
            return self._replace_draft(d)
        def prepare_repayment(customer_id:str,amount_paise:int)->dict:
            """Create a reviewable credit repayment; amount is positive integer paise. No money is recorded until the owner approves."""
            get_customer(customer_id)
            return self._replace_draft(self.store.prepare_action('repayment',customer_id,integer(amount_paise,1)))
        def prepare_restock(product_id:str,quantity:int)->dict:
            """Create a reviewable received-stock operation in catalogue units, not a supplier order."""
            get_product(product_id)
            if product_id in self.unconfirmed_suggestions:raise Conflict('Ask the owner to confirm the suggested product in a new request.')
            return self._replace_draft(self.store.prepare_action('restock',product_id,integer(quantity,1)))
        def get_low_stock()->dict:
            """List actual products at or below the reorder threshold, maximum 50."""
            p=self.store.summary()['low_stock'];return {'products':p[:50],'count':len(p)}
        def get_reorder_suggestions()->dict:
            """Derive review-only reorder quantities from current stock and configured threshold."""
            rows=get_low_stock()['products']
            return {'suggestions':[{'product_id':p['id'],'name':p['name'],'quantity':max(1,2*p['threshold']-p['stock']),'unit':p['unit'],'status':'review_only'} for p in rows]}
        def get_reorder_history()->dict:
            """Read recent recorded reorder-review events; does not place an order."""
            return {'events':self._snapshot()['events'][:30]}
        def get_summary()->dict:
            """Read all-time recorded sales, cash, credit, repayments and outstanding balances in paise."""
            s=self.store.summary();return {k:v for k,v in s.items() if k!='low_stock'}
        def get_recent_sales(limit:int=10)->dict:
            """Read recent committed sales, capped at 30."""
            return {'sales':self._snapshot()['sales'][:min(integer(limit,1),30)]}
        def get_customer_history(customer_id:str)->dict:
            """Read customer's purchases among last 100 shop sales; not lifetime history."""
            c=get_customer(customer_id);sales=[x['sale'] for x in self._snapshot()['sales'] if x['sale']['customer_id']==customer_id]
            return {'customer':c,'sales':sales[:20],'matching_recent_count':len(sales),'window':'last 100 shop sales'}
        def get_usual_items(customer_id:str)->dict:
            """Find frequent products and typical quantities in recent committed purchases. A suggestion, not an instruction to sell."""
            h=get_customer_history(customer_id);counts=Counter();quantities=defaultdict(list)
            for sale in h['sales']:
                for item in sale['items']:
                    counts[item['product_id']]+=1;quantities[item['product_id']].append(item['quantity'])
            return {'customer_id':customer_id,'suggestions':[{'product_id':p,'purchase_count':n,'typical_quantity':sorted(quantities[p])[len(quantities[p])//2]} for p,n in counts.most_common(10)],'sample_sales':len(h['sales']),'window':'up to 20 matching recent sales; ask owner to confirm items'}
        def get_credit_exposure()->dict:
            """Report aggregate receivables and top outstanding customer balances."""
            rows=sorted(self._snapshot()['customers'],key=lambda c:c['balance'],reverse=True)
            return {'outstanding':sum(x['balance'] for x in rows),'customers':[x for x in rows if x['balance']>0][:20]}
        def get_cash_position()->dict:
            """Report observed sales cash and repayments; not bank balance, profit or net cash flow."""
            s=get_summary();return {'cash_sales':s['cash_sales'],'repayments':s['repayments'],'recorded_cash_inflow':s['cash_sales']+s['repayments'],'limitations':'Expenses, bank balance and supplier payments are not tracked.'}
        def get_top_products()->dict:
            """Rank products by recorded revenue in the last 100 sales; not profit."""
            total=Counter();names={}
            for x in self._snapshot()['sales']:
                for p in x['sale']['items']:total[p['product_id']]+=p['amount'];names[p['product_id']]=p['name']
            return {'products':[{'product_id':id,'name':names[id],'revenue_paise':v} for id,v in total.most_common(10)],'window':'last 100 sales'}
        def get_recent_movements()->dict:
            """Read recent restock and repayment records."""
            return {'movements':self._snapshot()['movements'][:30]}
        def review_invoice_lines(lines:list[dict])->dict:
            """Match extracted invoice line descriptions to catalogue. Input lines have name, optional quantity/unit/amount; no inventory write."""
            if not 1<=len(lines)<=30:raise Conflict('Provide 1–30 invoice lines.')
            matches=[]
            for line in lines:
                label=line.get('name','')
                if not isinstance(label,str):raise Conflict('Invalid line description.')
                matches.append({'name':label[:120],'catalogue':self._search('products',label),'status':'requires_owner_verification'})
            return {'lines':matches,'status':'review_only'}
        def get_business_alerts()->dict:
            """Return actual low-stock and near-credit-limit signals. No messages or orders are sent."""
            low=get_low_stock();customers=self._snapshot()['customers']
            exposure=[{'customer_id':c['id'],'name':c['name'],'balance':c['balance'],'credit_limit':c['credit_limit']} for c in customers if c['balance']>0 and c['credit_limit']>0 and 5*c['balance']>=4*c['credit_limit']]
            return {'low_stock':low,'near_credit_limit':exposure[:30],'near_credit_limit_count':len(exposure),'status':'review_only'}
        def get_context()->dict:
            """Read the last validated entity references for this authenticated user; resolve them again before any draft."""
            return {'remembered':self.memory,'current':self.context}
        return {fn.__name__:(domain,fn) for domain,fn in [
            ('inventory',search_products),('customer',search_customers),('inventory',get_product),('customer',get_customer),
            ('inventory',check_stock),('credit',check_credit),('sales',prepare_sale),('credit',prepare_repayment),('inventory',prepare_restock),
            ('inventory',get_low_stock),('procurement',get_reorder_suggestions),('procurement',get_reorder_history),
            ('finance',get_summary),('sales',get_recent_sales),('customer',get_customer_history),('customer',get_usual_items),
            ('credit',get_credit_exposure),('finance',get_cash_position),('insights',get_top_products),('finance',get_recent_movements),
            ('document',review_invoice_lines),('proactive',get_business_alerts),('customer',get_context)]}
    def finish(self,status='completed'):
        if self.context and not self.read_only:self.store.save_agent_context({**self.memory,**self.context})
        record={'kind':'agent_workflow','workflow_id':self.workflow_id,'channel':self.channel,'status':status,'steps':list(self.trace),'model_calls':self.model_calls,'model_agents':list(self.agents),'draft_kind':self.draft.get('kind','sale') if self.draft else None,'draft_id':self.draft['draft_id'] if self.draft else None}
        self.store.record_workflow(record)
        return record
    def discard_pending(self):
        if not self.draft:return
        d=self.draft
        try:
            if d.get('kind')=='movement':self.store.cancel_action(d['draft_id'],d['confirmation_token'])
            else:self.store.cancel(d['draft_id'],d['confirmation_token'])
        except Conflict:pass
        self.draft=None
