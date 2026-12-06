import {tr,initLocalization} from './i18n.js';
import {WakeWord} from './wake.js';
import {initSetup} from './setup.js';
import {initStock,productRow,renderStockAlerts,lowStockToasts,itemQuantity,productQuantity,productTitle,stockLabel,entryUnit,productPayload} from './stock.js';
import {initCredit,renderCreditCustomers,renderCreditHistory,openUndoForSale} from './credit.js';
import {initAdmin} from './admin.js';
const $=id=>document.getElementById(id), money=n=>new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'}).format(n/100);
let providerCaps={},speechFallback=false,ttsNode=null,ttsEpoch=0,speechEpoch=0;
let state={products:[],customers:[],sales:[],events:[],movements:[]},summary=null,telemetry=[],loaded=false,draft=null,cloud=false,ws=null,ctx=null,stream=null,processor=null,source=null,chunks=[],recording=false,playAt=0,playing=[],replaying=null,connecting=false;
let authRequired=false,sessionKey='local',sessionEpoch=0,sessionRole=null;const isOwner=()=>sessionRole==='owner';let localSync=false,stateVersion=null,refreshGeneration=0,productLimit=100,customerLimit=100;let toastTimer;const note=(s,error=false)=>{$('notice').textContent=s;$('notice').className=error?'error':'success';clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('notice').textContent='',6000)};
async function api(path,body,headers={}){const epoch=sessionEpoch;const r=await fetch('/api/'+path,body===undefined?{headers}:{method:'POST',headers:{'Content-Type':'application/json',...headers},body:JSON.stringify(body)});const j=await r.json();if(epoch!==sessionEpoch)throw Error('Session changed.');if(r.status===401&&authRequired&&path!=='login'){lock();throw Error('Session expired. Sign in again.')}if(r.status===503&&path.startsWith('agent/'))throw Error('Assistant is not connected yet. You can still use your shop records.');if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:JSON.stringify(j.detail));return j}
let activeSheet=null,previousFocus=null;
function closeSheet(id){const d=$('sheet-'+id);if(activeSheet===id){activeSheet=null;previousFocus=null}if(d?.open)d.close()}
function openSheet(id){const d=$('sheet-'+id);if(!d||d.open||id==='review'&&!draft||$('main').hidden&&id!=='settings')return;if(activeSheet){if(activeSheet==='review'&&committing)return;closeSheet(activeSheet)}previousFocus=document.activeElement;activeSheet=id;d.showModal();d.scrollTop=0;if(id==='sale')updateEstimate()}
document.querySelectorAll('[data-sheet]').forEach(b=>b.addEventListener('click',()=>openSheet(b.dataset.sheet)));
document.querySelectorAll('[data-close]').forEach(b=>b.addEventListener('click',()=>{if(b.dataset.close==='review'&&committing)return;closeSheet(b.dataset.close)}));
document.querySelectorAll('.sheet[id^="sheet-"]').forEach(d=>{d.addEventListener('cancel',e=>{if(d.id==='sheet-review'&&committing)e.preventDefault()});d.addEventListener('close',()=>{if(activeSheet===d.id.slice(6)){activeSheet=null;previousFocus?.focus({preventScroll:true});previousFocus=null}})});
function navigate(name,focus){if(!['home','stock','voice','credit','activity','setup'].includes(name))name='home';document.querySelectorAll('[data-page]').forEach(p=>p.hidden=p.dataset.page!==name);document.querySelectorAll('[data-nav]').forEach(b=>{b.classList.toggle('active',b.dataset.nav===name);if(b.dataset.nav===name)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});history.replaceState(null,'','#'+name);window.scrollTo(0,0);if(focus)requestAnimationFrame(()=>{if($('sheet-'+focus))openSheet(focus);else $(focus)?.scrollIntoView({block:'start'})})}
document.querySelectorAll('[data-nav],[data-go]').forEach(b=>b.onclick=()=>navigate(b.dataset.nav||b.dataset.go,b.dataset.focus));window.addEventListener('hashchange',()=>navigate(location.hash.slice(1)));
$('date').textContent=new Intl.DateTimeFormat('en-IN',{weekday:'short',day:'numeric',month:'short'}).format(new Date());
function cardMetric(h,label,value,sub){const d=document.createElement('div');for(const [tag,cls,val] of [['div','metric-label',label],['strong','',value],['small','',sub]]){const n=document.createElement(tag);n.className=cls;n.textContent=tag==='strong'?val:tr(val);d.append(n)}h.append(d)}
function showRows(id,rows,empty){const el=$(id);el.replaceChildren();if(!rows.length){const box=document.createElement('div');box.className='empty';const icon=document.createElement('span');icon.className='empty-icon';icon.textContent='✦';const text=document.createElement('strong');text.textContent=tr(empty);box.append(icon,text);el.append(box);return}for(const [a,b] of rows){const div=document.createElement('div');div.className='row';const left=document.createElement('span'),right=document.createElement('strong');left.textContent=a;right.textContent=b;left.className='row-title';right.className='row-value';div.append(left,right);el.append(div)}}
function fill(select,items,placeholder){const old=select.value;select.replaceChildren(new Option(placeholder,''),...items.map(x=>new Option(x.name,x.id)));if(items.some(x=>x.id===old))select.value=old}
function showQuantityUnit(productId, field){
    const unitLabel=entryUnit(state.products.find(product=>product.id===productId));
    const suffix=field.querySelector('.quantity-unit');
    suffix.textContent=unitLabel;
    suffix.hidden=!unitLabel;
    field.querySelector('input').setAttribute('aria-label',tr('Quantity')+(unitLabel?' ('+unitLabel+')':''));
}
function itemRow(){
    const row=document.createElement('div');
    row.className='inline item';
    const product=document.createElement('select');
    product.required=true;
    fill(product,state.products,'Product');
    const field=document.createElement('span');
    field.className='quantity-field';
    const quantity=document.createElement('input');
    quantity.type='number';
    quantity.inputMode='numeric';
    quantity.min='1';
    quantity.step='1';
    quantity.required=true;
    quantity.placeholder='Qty';
    const suffix=document.createElement('span');
    suffix.className='quantity-unit';
    suffix.setAttribute('aria-hidden','true');
    field.append(quantity,suffix);
    showQuantityUnit(product.value,field);
    product.addEventListener('change',()=>showQuantityUnit(product.value,field));
    const remove=document.createElement('button');
    remove.type='button';
    remove.className='secondary';
    remove.textContent='Remove';
    remove.onclick=()=>row.remove();
    row.append(product,field,remove);
    $('items').append(row);
}
function selectRestockProduct(productId){
    const product=$('restockProduct');
    product.value=productId;
    showQuantityUnit(product.value,$('restockQuantity'));
}
$('restockProduct').addEventListener('change',event=>selectRestockProduct(event.target.value));
let stockFilter='all',creditFilter='all';
function recordRow(host,{name,detail,value,sub,initial,low=false,ratio=null,onClick,action,arrow=false}){
    const row=document.createElement('button');row.type='button';row.className='record-row';row.setAttribute('aria-label',tr(action)+' '+name);
    const avatar=document.createElement('span');avatar.className='record-avatar'+(low?' warning':'');avatar.textContent=initial;
    const body=document.createElement('span');body.className='record-main';const title=document.createElement('strong');title.textContent=name;const info=document.createElement('small');info.textContent=detail;body.append(title,info);
    if(ratio!==null){const meter=document.createElement('span');meter.className='record-meter';meter.setAttribute('role','meter');meter.setAttribute('aria-label','Credit limit used');meter.setAttribute('aria-valuemin','0');meter.setAttribute('aria-valuemax','100');meter.setAttribute('aria-valuenow',String(Math.round(ratio*100)));const bar=document.createElement('i');bar.style.width=(ratio*100)+'%';meter.append(bar);body.append(meter)}
    const end=document.createElement('span');end.className='record-end';const amount=document.createElement('strong');amount.textContent=value;const hint=document.createElement('small');hint.textContent=tr(sub);hint.className=low?'warning-text':'';
    if(arrow){
        const icon=document.createElement('span');
        icon.className='inline-arrow';
        icon.setAttribute('aria-hidden','true');
        hint.append(icon);
    }
    end.append(amount,hint);
    row.append(avatar,body,end);row.onclick=onClick;host.append(row)
}
function appendMore(host,remaining,callback){if(remaining<=0)return;const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent=tr('Show more')+' ('+remaining+')';button.onclick=callback;host.append(button)}
function renderProducts(){const f=$('productSearch').value.toLowerCase().trim(),h=$('products');const rows=state.products.filter(p=>(p.name+' '+(p.pack_size||'')).toLowerCase().includes(f)&&(stockFilter==='all'||p.stock<=p.threshold));h.replaceChildren();if(!rows.length){showRows('products',[],loaded?'No matching products':'Connect to load your catalogue.');return}for(const p of rows.slice(0,productLimit))productRow(h,p,{onRestock:()=>{openSheet('restock');selectRestockProduct(p.id)}});appendMore(h,rows.length-productLimit,()=>{productLimit+=100;renderProducts()})} // row markup: static/stock.js
function renderCustomers(){renderCreditCustomers()} // static/credit.js: sorted list, badges, customer sheet
document.querySelectorAll('[data-stock-filter]').forEach(b=>b.onclick=()=>{stockFilter=b.dataset.stockFilter;productLimit=100;document.querySelectorAll('[data-stock-filter]').forEach(x=>{x.classList.toggle('active',x===b);x.setAttribute('aria-pressed',String(x===b))});renderProducts()});
document.querySelectorAll('[data-credit-filter]').forEach(b=>b.onclick=()=>{creditFilter=b.dataset.creditFilter;customerLimit=100;document.querySelectorAll('[data-credit-filter]').forEach(x=>{x.classList.toggle('active',x===b);x.setAttribute('aria-pressed',String(x===b))});renderCustomers()});
function renderHistory(){renderCreditHistory()} // static/credit.js: transactions with Undo sale
function render(){const k=summary,h=$('metrics');h.replaceChildren();for(const [label,val,sub] of [['Total sales',k?money(k.total_sales):'—',k?k.sale_count+' recorded sales':'Not connected'],['Outstanding credit',k?money(k.outstanding):'—','Customer balances'],['Cash collected',k?money(k.cash_sales+k.repayments):'—','Sales and repayments'],['Low-stock items',k?k.low_stock.length:'—','Reorder review']])cardMetric(h,label,val,sub);$('onboarding').hidden=!loaded||state.products.length>0||!isOwner();document.querySelector('#page-stock [data-go=setup]').hidden=!isOwner();
const stock=$('stockMetrics');stock.replaceChildren();cardMetric(stock,'Products',loaded?state.products.length:'—','Your catalogue');cardMetric(stock,'Low stock',k?k.low_stock.length:'—','At or below threshold');cardMetric(stock,'Recent deliveries',loaded?state.movements.filter(x=>x.kind==='restock').length:'—','Stock receipts');
$('productCount').textContent=loaded?state.products.length+' items':'Unavailable';$('customerCount').textContent=loaded?state.customers.length+' customers':'Unavailable';$('outstanding').textContent=k?money(k.outstanding):'—';$('customerTotal').textContent=loaded?state.customers.length+' customers':'— customers';$('repaymentTotal').textContent=k?money(k.repayments)+' repaid':'— repaid';
renderProducts();renderCustomers();renderHistory();renderStockAlerts();const events=state.events.map(e=>[e.product+' · remaining '+productQuantity(e.remaining,e.product_id),'Reorder +'+productQuantity(e.suggested_quantity,e.product_id)]);showRows('events',events,loaded?'No reorder drafts':'Connect to view reorder drafts.');showRows('homeEvents',events.slice(0,3),loaded?'You’re all caught up':'Connect to view alerts.');showRows('lowStock',(k?.low_stock||[]).map(p=>[productTitle(p),stockLabel(p)]),loaded?'No low-stock products':'Connect to view stock.');
fill($('saleCustomer'),state.customers,'Walk-in customer');
fill($('restockProduct'),state.products,'Select product');
showQuantityUnit($('restockProduct').value,$('restockQuantity'));
fill($('repayCustomer'),state.customers,'Select customer');
for(const select of $('items').querySelectorAll('select')){
    fill(select,state.products,'Product');
    showQuantityUnit(select.value,select.closest('.item').querySelector('.quantity-field'));
}
if(!$('items').children.length)itemRow();
const a=$('agentMetrics');a.replaceChildren();
cardMetric(a,'AI events',loaded?telemetry.length:'—','Recent recorded events');
function metric(kind,field,label){
    const times=telemetry.filter(event=>event.kind===kind).map(event=>event[field]).filter(Number.isFinite).sort((x,y)=>x-y);
    cardMetric(a,label,times.length?Math.round(times[Math.ceil(times.length*.95)-1])+' ms':'—','P95 · '+times.length+' observations');
}
metric('adk_command','elapsed_ms','Typed command');
metric('gemini_live_turn','server_end_to_draft_ms','Voice to draft');
showRows('trace',telemetry.slice(0,12).map(t=>[t.kind==='gemini_live_turn'?'Gemini Live turn':'ADK command',Number.isFinite(t.server_end_to_draft_ms??t.elapsed_ms)?Math.round(t.server_end_to_draft_ms??t.elapsed_ms)+' ms':'Recorded']),'No measured AI executions yet.');$('rawTrace').textContent=JSON.stringify(telemetry,null,2)}
let workflows=[],alerts=null;
function renderIntelligence(){const count=(alerts?.low_stock?.count||0)+(alerts?.near_credit_limit_count||0);$('briefingHint').textContent=!loaded?'Stock, sales and credit insights':count?count+' stock or credit signal'+(count===1?'':'s')+' to review':'No stock or credit risk signals';const h=$('workflowList');h.replaceChildren();if(!workflows.length){h.textContent=tr('No agent workflows recorded yet.')}for(const w of workflows.slice(0,12)){const d=document.createElement('div');d.className='trace-card';const title=document.createElement('strong');title.textContent=({voice:'Voice request',text:'Typed request',briefing:'Business briefing',scheduled:'Daily briefing',document:'Invoice review'})[w.channel]||'Assistant request';title.textContent+=' · '+(w.status==='completed'?'Complete':'Needs attention');d.append(title);const sub=document.createElement('p');sub.textContent=w.steps.length+' tool steps · '+(w.draft_kind?'Reviewable '+w.draft_kind:'Read-only / no draft');d.append(sub);for(const s of w.steps){const row=document.createElement('div');row.className='step-line';const label=document.createElement('span'),time=document.createElement('small');label.textContent=userTool(s.tool);time.textContent=(s.status==='ok'?'Done':'Check')+' · '+Math.round(s.elapsed_ms)+' ms';row.append(label,time);d.append(row)}h.append(d)}
const rows=[];for(const p of alerts?.low_stock?.products||[])rows.push([productTitle(p)+' · low stock',stockLabel(p)]);for(const c of alerts?.near_credit_limit||[])rows.push([c.name+' · near credit limit',money(c.balance)]);showRows('businessAlerts',rows,loaded?'No stock or credit risk signals.':'Connect to load signals.')}
async function readState(){
    if(!localSync)return {state:await api('state'),version:null};
    const previous=state,version=stateVersion;
    const response=await api('state',undefined,{'X-Hisaab-State-Version':version||'0'});
    // Older servers ignore the opt-in header; retain full-snapshot compatibility.
    if(!response.changed||typeof response.version!=='string')return {state:response,version:null};
    return {state:{...previous,...response.changed},version:response.version};
}
async function refreshLedger(){
    const epoch=sessionEpoch,generation=++refreshGeneration;
    const [next,nextSummary,nextAlerts]=await Promise.all([readState(),api('summary?include_low_stock=false'),api('agent/alerts')]);
    if(epoch!==sessionEpoch||generation!==refreshGeneration)return;
    state=next.state;stateVersion=next.version;summary={...nextSummary,low_stock:state.products.filter(p=>p.stock<=p.threshold)};alerts=nextAlerts;render();renderIntelligence();
}
function rememberWorkflow(workflow){
    if(!workflow)return;
    workflows=[workflow,...workflows.filter(w=>w.workflow_id!==workflow.workflow_id)].slice(0,30);
    showWorkflow(workflow);renderIntelligence();
}
async function refresh(){const epoch=sessionEpoch,generation=++refreshGeneration;const [next,k,t,w,a,b]=await Promise.all([readState(),api('summary?include_low_stock=false'),api('telemetry'),api('agent/workflows'),api('agent/alerts'),api('agent/briefing')]);if(epoch!==sessionEpoch||generation!==refreshGeneration)return;const s=next.state;stateVersion=next.version;if(b){$('briefingResult').textContent=b.reply;showObservations($('briefingResult'),b.observations);}state=s;summary={...k,low_stock:s.products.filter(p=>p.stock<=p.threshold)};telemetry=t;workflows=w;alerts=a;loaded=true;render();renderIntelligence()}
$('productSearch').oninput=()=>{productLimit=100;renderProducts()};$('customerSearch').oninput=()=>{customerLimit=100;renderCustomers()};$('historySearch').oninput=renderHistory;$('refreshActivity').onclick=()=>refresh().then(()=>note('Refreshed.')).catch(e=>note(e.message,true));
// Product sheet unit labels and hints: static/stock.js (initStock).
function form(id,fn){$(id).addEventListener('submit',async e=>{e.preventDefault();const el=e.target,b=el.querySelector('button[type=submit],button:not([type])');if(el.dataset.busy)return;el.dataset.busy='1';const errBox=el.querySelector('.form-error')||document.createElement('p');errBox.className='form-error';errBox.setAttribute('role','alert');errBox.textContent='';if(!errBox.parentNode)el.append(errBox);if(b){b.disabled=true;b.setAttribute('aria-busy','true')}try{const result=await fn(new FormData(el),el);if(['product','customer','restock','repay'].includes(id)&&result!==false)closeSheet(id);if(['product','customer'].includes(id))await refreshLedger()}catch(err){errBox.textContent=err.message;note(err.message,true)}finally{delete el.dataset.busy;if(b){b.disabled=false;b.removeAttribute('aria-busy')}}})}
form('product',async(f,el)=>{await api('products',productPayload(f));el.reset();note('Product saved.')});
form('customer',async(f,el)=>{await api('customers',{name:f.get('name'),credit_limit:Math.round(Number(f.get('limit'))*100)});el.reset();note('Customer saved.')});
$('addItem').onclick=itemRow;
let committing=false;
function renderSaleDetails(host,p){
    const name=document.createElement('strong');name.textContent=p.customer;const total=document.createElement('div');total.className='draft-total';total.textContent=money(p.total);host.append(name,total);for(const item of p.items){const row=document.createElement('div');row.className='row';const l=document.createElement('span'),v=document.createElement('strong');l.textContent=item.name+' · '+itemQuantity(item);v.textContent=money(item.amount);row.append(l,v);host.append(row)}const cards=document.createElement('div');cards.className='draft-breakdown';for(const [label,value] of [['Cash',p.cash],['Credit',p.credit],['New outstanding',p.new_balance],['Credit limit',p.credit_limit]]){const c=document.createElement('div'),v=document.createElement('strong');c.textContent=tr(label);v.textContent=money(value);c.append(v);cards.append(c)}host.append(cards);for(const issue of p.issues){const line=document.createElement('div');line.className='draft-error';line.textContent=tr(issue);host.append(line)}for(const warning of p.warnings||[]){const line=document.createElement('div');line.className='draft-warning';line.setAttribute('role','status');line.textContent=tr(warning);host.append(line)}
}
function showDraft(d){draft=d;$('reviewShortcut').hidden=!d;const host=$('draft');host.replaceChildren();$('draftPanel').classList.toggle('has-draft',!!d);$('cancel').disabled=!d||committing;$('approve').disabled=!d?.preview.can_confirm||committing;if(!d){const p=document.createElement('div');p.className='empty';p.textContent='No pending sale. Review a bill before it is recorded.';host.append(p);return}const p=d.preview;if(d.kind==='movement'){const title=document.createElement('strong');title.textContent=tr(p.kind==='repayment'?'Review repayment':'Review stock receipt');const val=document.createElement('div');val.className='draft-total';const fmt=x=>p.kind==='repayment'?money(x):productQuantity(x,p.entity_id,p.unit);val.textContent=fmt(p.amount);host.append(title,val);const who=document.createElement('p');who.textContent=p.name;host.append(who);for(const [label,value] of [['Before',p.prior_value],['After',p.new_value]]){const row=document.createElement('div');row.className='row';const l=document.createElement('span'),v=document.createElement('strong');l.textContent=tr(label);v.textContent=fmt(value);row.append(l,v);host.append(row)}for(const issue of p.issues){const e=document.createElement('div');e.className='draft-error';e.textContent=tr(issue);host.append(e)}return}renderSaleDetails(host,p);if(p.can_confirm){const ok=document.createElement('div');ok.className='draft-ready';ok.textContent='✓ Validated · Awaiting owner approval';host.append(ok)}}
function draftRoute(d){return (d.kind==='movement'?'actions/':'drafts/')+d.draft_id}async function discard(d){if(d)await api(draftRoute(d)+'/cancel',{confirmation_token:d.confirmation_token})}
async function acceptDraft(d){const epoch=sessionEpoch;if(committing){await discard(d).catch(()=>{});return}if(draft&&draft.draft_id!==d.draft_id)await discard(draft).catch(()=>note('Old draft expires automatically. Do not reuse it.',true));if(epoch!==sessionEpoch)return;showDraft(d);navigate('voice');openSheet('review')}
form('sale',async()=>{if(committing)throw Error('Finish the current approval first.');const items=[...$('items').querySelectorAll('.item')].map(d=>({product_id:d.querySelector('select').value,quantity:Number(d.querySelector('input').value)}));await acceptDraft(await api('drafts',{customer_id:$('saleCustomer').value||null,items,cash_paise:$('cash').value===''?null:Math.round(Number($('cash').value)*100)}))});
let receiptReference='';$('copyReceipt').onclick=async()=>{if(!receiptReference)return;try{await navigator.clipboard.writeText(receiptReference);$('copyReceipt').textContent='Reference copied'}catch{note('Copy unavailable on this device.',true)}};function showReceipt(r,d){receiptReference=r.transaction_id||r.id;$('copyReceipt').textContent=tr('Copy transaction reference');const host=$('receiptBody');host.replaceChildren();const check=document.createElement('div');check.className='receipt-check';check.textContent='✓';const amount=document.createElement('h3');amount.textContent=d.kind==='movement'?(r.kind==='repayment'?money(r.amount):productQuantity(r.amount,r.entity_id,d.preview.unit)):money(r.sale.total);const desc=document.createElement('p');desc.textContent=d.kind==='movement'?tr(r.kind==='repayment'?'Repayment received':'Stock received'):'Sale recorded for '+r.sale.customer;host.append(check,amount,desc);const rows=d.kind==='movement'?[['Record',d.preview.name],['New balance / stock',r.kind==='repayment'?money(r.new_value):productQuantity(r.new_value,r.entity_id,d.preview.unit)]]:[...r.sale.items.map(x=>[x.name+' · '+itemQuantity(x),money(x.amount)]),['Cash',money(r.sale.cash)],['Credit',money(r.sale.credit)]];for(const [l,v] of rows){const row=document.createElement('div'),left=document.createElement('span'),right=document.createElement('strong');row.className='row';left.textContent=tr(l);right.textContent=v;row.append(left,right);host.append(row)}const id=document.createElement('p');id.textContent=tr('Reference')+': '+(r.transaction_id||r.id);id.className='muted';host.append(id);closeSheet('review');openSheet('receipt')}
$('approve').onclick=async()=>{if(!draft||committing)return;const d=draft;committing=true;$('approve').disabled=$('cancel').disabled=true;try{const r=await api(draftRoute(d)+'/commit',{approved:true,confirmation_token:d.confirmation_token});showDraft(null);showReceipt(r,d);note('Transaction recorded.');if(d.kind!=='movement')lowStockToasts(r.sale);
    const epoch=sessionEpoch;
    await refreshLedger().catch(()=>{
        if(epoch===sessionEpoch)note('Transaction recorded. Refresh to see updated totals.');
    })}catch(e){const p=document.createElement('div');p.className='draft-error';p.textContent=e.message;$('draft').append(p);note(e.message,true)}finally{committing=false;if(draft){$('approve').disabled=!draft.preview.can_confirm;$('cancel').disabled=false}}};
$('cancel').onclick=async()=>{if(!draft||committing)return;committing=true;showDraft(draft);try{await discard(draft);showDraft(null);closeSheet('review');note('Draft discarded. No records changed.')}catch(e){note(e.message,true)}finally{committing=false;showDraft(draft)}};
async function movement(kind,id,amount){if(!id)throw Error(tr('Choose a record first.'));await acceptDraft(await api('actions',{kind,entity_id:id,amount}));return false}
form('restock',f=>movement('restock',$('restockProduct').value,Number(f.get('amount'))));form('repay',f=>movement('repayment',$('repayCustomer').value,Math.round(Number(f.get('amount'))*100)));
function userTool(s){return ({search_products:'Finding products',search_customers:'Finding customer',get_product:'Checking product',get_customer:'Checking customer',check_stock:'Checking stock',check_credit:'Checking credit limit',prepare_sale:'Preparing bill',prepare_restock:'Preparing stock receipt',prepare_repayment:'Preparing repayment',get_summary:'Reviewing business totals',get_low_stock:'Reviewing stock levels',get_reorder_suggestions:'Preparing reorder suggestions',get_usual_items:'Checking purchase patterns',get_business_alerts:'Checking business risks',review_invoice_lines:'Matching invoice items'})[s]||s.replaceAll('_',' ')}
function showWorkflow(w){const h=$('currentWorkflow');h.replaceChildren();if(!w)return;const title=document.createElement('strong');title.textContent='Assistant activity · '+(w.status==='completed'?'Complete':'Needs attention');h.append(title);for(const s of w.steps||[]){const row=document.createElement('div'),left=document.createElement('span'),right=document.createElement('small');row.className='step-line';left.textContent=userTool(s.tool);right.textContent=s.status==='ok'?'Done':'Check';row.append(left,right);h.append(row)}}
function showObservations(h,items){if(!items?.length)return;const d=document.createElement('details'),s=document.createElement('summary'),pre=document.createElement('pre');s.textContent='View supporting records';pre.textContent=JSON.stringify(items,null,2);d.append(s,pre);h.append(d)}
async function streamCommand(text,onProgress){const epoch=sessionEpoch;const response=await fetch('/api/agent/command/stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text})});if(epoch!==sessionEpoch){await response.body?.cancel();throw Error('Session changed.')}if(response.status===401&&authRequired){lock();throw Error('Session expired. Sign in again.')}if(!response.ok){if(response.status===503)throw Error('Assistant is not connected yet. You can still record sales manually.');const j=await response.json();throw Error(typeof j.detail==='string'?j.detail:'Unable to reach assistant.')}const reader=response.body.getReader(),decoder=new TextDecoder();let buf='',out=null;try{while(true){const {done,value}=await reader.read();if(epoch!==sessionEpoch)throw Error('Session changed.');if(done)break;buf+=decoder.decode(value,{stream:true});let n;while((n=buf.indexOf('\n'))>=0){const line=buf.slice(0,n);buf=buf.slice(n+1);if(!line)continue;const m=JSON.parse(line);if(m.type==='progress')onProgress(m.data);else if(m.type==='result')out=m.data;else if(m.type==='error')throw Error(m.message)}}}finally{await reader.cancel().catch(()=>{})}if(!out)throw Error('Assistant connection ended. Please try again.');return out}
function progressText(p){return p.tool?userTool(p.tool)+(p.status==='error'?' — check needed':''):p.agent&&p.agent!=='hisaab_orchestrator'?'Consulting '+p.agent.replace('_agent','').replaceAll('_',' '):'Checking your request'}
form('command',async()=>{const text=$('instruction').value.trim();if(!text)return;if(recording||$('orb').classList.contains('processing'))throw Error('Finish your voice request first.');$('instruction').value='';closeReplyBubble();appendMessage('user',text);closeReplyBubble();$('reply').textContent='Looking into that…';$('reply').classList.add('loading-dots');$('currentWorkflow').replaceChildren();try{const r=await streamCommand(text,p=>{$('reply').textContent=progressText(p)+'…';const row=document.createElement('div');row.className='step-line';row.textContent=progressText(p);$('currentWorkflow').append(row)});$('reply').textContent='';$('reply').dataset.latest=r.reply||'';if(r.reply){appendMessage('agent',r.reply);closeReplyBubble()}showObservations($('reply'),r.observations);rememberWorkflow(r.workflow);if(r.draft)await acceptDraft(r.draft);if(r.undo_candidate)openUndoForSale(r.undo_candidate)}catch(e){$('reply').textContent=e.message;throw e}finally{$('reply').classList.remove('loading-dots')}});
function appendMessage(role,text){const h=$('transcript');h.querySelector('.empty')?.remove();const last=h.lastElementChild;if(last?.dataset.role===role&&!last.dataset.closed)last.querySelector('.message-text').textContent+=text;else{const d=document.createElement('div'),label=document.createElement('small'),body=document.createElement('div');d.className='message '+role;d.dataset.role=role;label.textContent=role==='user'?tr('You'):'Hisaab';body.className='message-text';body.textContent=text;d.append(label,body);h.append(d)}h.scrollTop=h.scrollHeight}
$('clearTranscript').onclick=()=>{$('transcript').replaceChildren();$('reply').textContent=''};
function openDB(owner=sessionKey){if(!owner)return Promise.reject(Error('Sign in required.'));return new Promise((resolve,reject)=>{let req=indexedDB.open('hisaab-audio-'+owner,1);req.onupgradeneeded=()=>req.result.createObjectStore('queue',{keyPath:'id'});req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error)})}
async function dbOp(mode,fn,owner=sessionKey){const db=await openDB(owner);try{return await new Promise((res,rej)=>{const tx=db.transaction('queue',mode);const req=fn(tx.objectStore('queue'));tx.oncomplete=()=>res(req.result);tx.onerror=()=>rej(tx.error);tx.onabort=()=>rej(tx.error)})}finally{db.close()}}
async function queueAudio(parts){const epoch=sessionEpoch,owner=sessionKey;if(!parts.length||!owner)return;const total=parts.reduce((a,b)=>a+b.byteLength,0);if(total<3200)return;if(!confirm(tr('Save this recording locally for later review and processing? It will not commit anything.')))return;const records=await dbOp('readonly',s=>s.getAll(),owner);if(epoch!==sessionEpoch)return;if(records.length>=10)throw Error('Offline queue is full; delete an old recording.');await dbOp('readwrite',s=>s.put({id:crypto.randomUUID(),created:Date.now(),pcm:new Blob(parts,{type:'application/octet-stream'})}),owner);if(epoch===sessionEpoch)await renderQueue()}
async function renderQueue(){const epoch=sessionEpoch,owner=sessionKey;const records=await dbOp('readonly',s=>s.getAll(),owner);if(epoch!==sessionEpoch)return;const recent=records.filter(x=>Date.now()-x.created<86400000);for(const x of records.filter(x=>Date.now()-x.created>=86400000))await dbOp('readwrite',s=>s.delete(x.id),owner);if(epoch!==sessionEpoch)return;$('queueCount').textContent=recent.length+' queued';const el=$('queue');el.replaceChildren();if(!recent.length){el.textContent='No saved recordings. Audio expires after 24 hours.';return}for(const item of recent){const d=document.createElement('div');d.className='queue-row';d.textContent='Queued audio · '+new Date(item.created).toLocaleString()+' ';const replay=document.createElement('button');replay.type='button';replay.className='primary';replay.textContent=item.processed?'Process again':'Process';replay.disabled=!cloud||!navigator.onLine;replay.onclick=async()=>{if(epoch!==sessionEpoch||draft||recording||connecting||replaying)return;if(item.processed&&!confirm('This audio was already processed. Review carefully to avoid a duplicate sale. Continue?'))return;try{await ensureAudio();await connect();if(epoch!==sessionEpoch)return;const socket=ws;replaying=item.id;const buf=await item.pcm.arrayBuffer();for(let i=0;i<buf.byteLength;i+=3200){if(epoch!==sessionEpoch||socket!==ws||socket.readyState!==WebSocket.OPEN)throw Error('Voice session closed.');socket.send(buf.slice(i,i+3200));await new Promise(r=>setTimeout(r,100))}if(epoch===sessionEpoch&&socket===ws&&socket.readyState===WebSocket.OPEN){socket.voiceStoppedAt=performance.now();socket.send(JSON.stringify({type:'end_audio'}));watchVoiceReply(socket)}}catch(e){if(epoch===sessionEpoch)replaying=null;note(e.message,true)}};const del=document.createElement('button');del.type='button';del.className='secondary';del.textContent='Delete';del.onclick=async()=>{if(epoch!==sessionEpoch)return;await dbOp('readwrite',s=>s.delete(item.id),owner);if(epoch===sessionEpoch)await renderQueue()};d.append(replay,del);el.append(d)}}
async function ensureAudio(){
    if(!ctx){
        const AC=window.AudioContext||window.webkitAudioContext;
        if(!AC)throw Error('Audio is not supported.');
        const audio=new AC();
        try{
            if(!audio.audioWorklet)throw Error('Use a current browser over HTTPS.');
            await audio.audioWorklet.addModule('/assets/audio-worklet.js');
            ctx=audio;
        }catch(error){await audio.close().catch(()=>{});throw error}
    }
    await ctx.resume();
}
function stopPlayback(){ttsEpoch++;try{ttsNode?.stop()}catch{};ttsNode=null;for(const node of playing){try{node.stop()}catch{}}playing=[];playAt=0;$('waveform').classList.remove('speaking');$('mutePlayback').hidden=true} $('mutePlayback').onclick=()=>stopPlayback();
function playPCM(buf){if(!ctx)return;const raw=new Int16Array(buf);const audio=ctx.createBuffer(1,raw.length,24000),out=audio.getChannelData(0);for(let i=0;i<raw.length;i++)out[i]=raw[i]/32768;const node=ctx.createBufferSource();node.buffer=audio;node.connect(ctx.destination);playAt=Math.max(ctx.currentTime,playAt);node.start(playAt);playAt+=audio.duration;playing.push(node);$('waveform').classList.add('speaking');$('mutePlayback').hidden=false;node.onended=()=>{playing=playing.filter(x=>x!==node);if(!playing.length){$('waveform').classList.remove('speaking');$('mutePlayback').hidden=true}}}
let voicePreview = null;
// Each assistant turn gets its own bubble; a turn that never completes must not freeze the screen.
const VOICE_REPLY_TIMEOUT_MS=30000;let voiceReplyTimer=null;
function closeReplyBubble(){const last=$('transcript').lastElementChild;if(last?.dataset.role)last.dataset.closed='1'}
function watchVoiceReply(sock){clearTimeout(voiceReplyTimer);voiceReplyTimer=setTimeout(()=>{if(ws!==sock||!replaying&&!$('orb').classList.contains('processing'))return;ws=null;try{sock.close()}catch{}resetVoiceRequest('No answer from the assistant. Try again.')},VOICE_REPLY_TIMEOUT_MS)}
function resetVoiceRequest(message){
    clearTimeout(voiceReplyTimer);    clearVoicePreview();stopPlayback();replaying=null;
    $('orb').classList.remove('processing');
    $('cancelVoice').hidden=true;
    $('mic').disabled=recording||startingRecording;
    $('voiceHeading').textContent=tr('Tap to speak');
    $('liveLabel').textContent=tr('READY');
    $('voiceStatus').textContent=message;
    $('liveProgress').textContent='';
}
$('cancelVoice').onclick=()=>{
    if(draft||committing||recording)return;
    const socket=ws;ws=null;
    try{socket?.close()}catch{}
    resetVoiceRequest('Request cancelled. Start again when ready.');
};
function clearVoicePreview(turn){
    if(turn!==undefined&&voicePreview?.turn_index!==turn)return;
    voicePreview=null;
    const card=$('voicePreview');
    card.hidden=true;
    $('voicePreviewDetails').replaceChildren();
}
function renderVoicePreview(message){
    voicePreview=message;
    const details=$('voicePreviewDetails');
    details.replaceChildren();
    renderSaleDetails(details,message.data);
    $('voicePreview').hidden=false;
}
function reportVoiceRender(socket,turn,stage,isVisible){
    const stopped=socket.voiceStoppedAt;
    if(stopped===undefined||!Number.isSafeInteger(turn))return;
    // Wait until the DOM update has had a frame to render.
    requestAnimationFrame(()=>requestAnimationFrame(()=>{
        if(ws!==socket||socket.readyState!==WebSocket.OPEN||document.hidden||!isVisible())return;
        socket.send(JSON.stringify({type:'client_timing',turn_index:turn,stage,elapsed_ms:performance.now()-stopped}));
    }));
}
async function connect(){
    const epoch=sessionEpoch;
    if(ws&&ws.readyState===WebSocket.OPEN&&ws.ready)return;
    if(connecting)throw Error('Already connecting');
    connecting=true;
    try{
        await new Promise((resolve,reject)=>{
            const protocol=location.protocol==='https:'?'wss:':'ws:';
            const sock=new WebSocket(protocol+'//'+location.host+'/ws/live');
            ws=sock;
            sock.binaryType='arraybuffer';
            const timeout=setTimeout(()=>{sock.close();reject(Error('Live connection timed out'))},12000);
            sock.onmessage=async e=>{
                if(sock!==ws||epoch!==sessionEpoch)return;
                if(e.data instanceof ArrayBuffer){playPCM(e.data);return}
                const m=JSON.parse(e.data);
                if(m.type==='ready'){
                    clearTimeout(timeout);sock.ready=true;resolve();
                    $('voiceStatus').textContent='Assistant connected.';
                    $('liveLabel').textContent='CONNECTED';
                }else if(m.type==='error'){
                    clearTimeout(timeout);reject(Error(m.text));note(m.text,true);replaying=null;
                    if(m.code==='turn_timeout'){
                        ws=null;try{sock.close()}catch{}
                        resetVoiceRequest(m.text);
                    }else clearVoicePreview();
                }else if(m.type==='draft_preview'){
                    if(draft||committing)return;
                    renderVoicePreview(m);
                    reportVoiceRender(sock,m.turn_index,'preview',()=>voicePreview===m&&!$('page-voice').hidden);
                }else if(m.type==='draft_preview_cleared'){
                    clearVoicePreview(m.turn_index);
                }else if(m.type==='draft'){
                    clearVoicePreview();
                    $('cancelVoice').hidden=true;
                    await acceptDraft(m.data);
                    reportVoiceRender(sock,m.turn_index,'draft',()=>draft===m.data&&$('sheet-review').open);
                }else if(m.type==='undo_candidate'){
                    openUndoForSale(m.data);
                }else if(m.type==='workflow'){
                    rememberWorkflow(m.data);$('liveProgress').textContent='Review complete';
                }else if(m.type==='workflow_progress'){
                    $('liveProgress').textContent=progressText(m.data);
                }else if(m.type==='input_transcription'||m.type==='output_transcription'){
                    appendMessage(m.type==='input_transcription'?'user':'agent',m.text);
                }else if(m.type==='interrupted'){
                    closeReplyBubble();clearVoicePreview();stopPlayback();
                }else if(m.type==='turn_complete'){
                    closeReplyBubble();clearTimeout(voiceReplyTimer);
                    $('cancelVoice').hidden=true;
                    $('orb').classList.remove('processing');
                    $('voiceHeading').textContent=tr('Tap to speak');
                    $('mic').disabled=false;
                    $('liveLabel').textContent=tr('READY');
                    $('voiceStatus').textContent='Ready for your next request.';
                    if(replaying){
                        const id=replaying;replaying=null;
                        const item=await dbOp('readonly',s=>s.get(id));
                        if(item){item.processed=true;await dbOp('readwrite',s=>s.put(item))}
                        await renderQueue();
                    }
                }
            };
            sock.onerror=()=>{clearTimeout(timeout);reject(Error('Cannot connect to Gemini Live.'))};
            sock.onclose=()=>{
                clearTimeout(timeout);sock.ready=false;reject(Error('Live connection closed'));
                if(sock!==ws||epoch!==sessionEpoch)return;
                clearVoicePreview();
                $('cancelVoice').hidden=true;
                stopPlayback();
                replaying=null;
                $('orb').classList.remove('processing');
                if(!recording)$('mic').disabled=false;
                $('liveLabel').textContent='DISCONNECTED';
                $('voiceStatus').textContent='Connection lost. You can save recordings for later.';
            };
        });
    }finally{connecting=false}
}

function pcm16(input,rate){const ratio=rate/16000,len=Math.floor(input.length/ratio),out=new Int16Array(len);for(let i=0;i<len;i++){const start=Math.floor(i*ratio),end=Math.max(start+1,Math.floor((i+1)*ratio));let sum=0;for(let k=start;k<end&&k<input.length;k++)sum+=input[k];const v=Math.max(-1,Math.min(1,sum/(end-start)));out[i]=v<0?v*32768:v*32767}return out.buffer}
let maxTimer=null,recordTimer=null,recordStart=0,stopping=false,startingRecording=false,recordMute=null;
// Hey Hisaab (static/wake.js): wake-started sessions stop by themselves once the speaker goes quiet.
const WAKE_SPEECH_LEVEL=.02,WAKE_SILENCE_MS=1500,WAKE_NO_SPEECH_MS=8000;
const WAKE_MESSAGES={listening:'Listening for “Hey Hisaab”',paused:'Hey Hisaab paused',downloading:'Downloading speech pack…',unsupported:'Hey Hisaab needs Chrome',unavailable:'On-device speech isn’t available in this browser',error:'Microphone permission is needed for Hey Hisaab',off:'Hey Hisaab is off'};
let handsFree=false,heardSpeechAt=0,quietSince=0;
const wake=new WakeWord({
 canListen:()=>cloud&&navigator.onLine&&!draft&&!recording&&!connecting&&!startingRecording&&!replaying&&!stopping&&!playing.length&&!ttsNode&&!$('command').dataset.busy&&!$('orb').classList.contains('processing')&&document.visibilityState==='visible'&&!$('main').hidden&&!document.querySelector('dialog[open]'),
 onWake:()=>{navigate('voice');handsFree=true;$('mic').click()},
 onStatus:state=>{$('wakeStatus').textContent=WAKE_MESSAGES[state];$('wakeToggle').setAttribute('aria-pressed',String(['listening','paused','downloading'].includes(state)))}
});
$('wakeToggle').onclick=()=>{if(wake.armed||wake.arming)wake.disarm();else wake.arm()};
function hearHandsFree(level){
 const now=Date.now();
 if(level>=WAKE_SPEECH_LEVEL){heardSpeechAt=now;quietSince=0;return}
 if(!quietSince)quietSince=now;
 if(heardSpeechAt?now-quietSince>=WAKE_SILENCE_MS:now-recordStart>=WAKE_NO_SPEECH_MS)stopRecording();
}
$('mic').onclick=async()=>{
    const epoch=sessionEpoch,auto=handsFree;handsFree=false;
    if(draft||recording||connecting||startingRecording||replaying||stopping||$('command').dataset.busy||$('orb').classList.contains('processing'))return;
    startingRecording=true;
    $('mic').disabled=true;
    let acquired=null,input=null,worklet=null,mute=null;
    try{
        clearVoicePreview();$('liveProgress').textContent='';$('currentWorkflow').replaceChildren();
        if(!navigator.mediaDevices)throw Error('Microphone requires localhost or HTTPS.');
        await ensureAudio();
        if(epoch!==sessionEpoch)return;
        if(speechFallback){
            if(!navigator.onLine)throw Error('Speech fallback requires internet.');
            if(ws){const previous=ws;ws=null;try{previous.close()}catch{}}
        }else if(cloud&&navigator.onLine){
            try{await connect()}catch(e){if(epoch!==sessionEpoch)return;note(e.message+' Recording may be queued locally.',true)}
        }else if(!confirm('Cloud unavailable. Record audio to queue for later review?'))return;
        if(epoch!==sessionEpoch)return;
        if(ws)delete ws.voiceStoppedAt;
        stopPlayback();
        $('voiceStatus').textContent='Starting microphone…';
        acquired=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true}});
        if(epoch!==sessionEpoch)return;
        input=ctx.createMediaStreamSource(acquired);
        worklet=new AudioWorkletNode(ctx,'hisaab-pcm');
        mute=ctx.createGain();mute.gain.value=0;
        chunks=[];
        worklet.port.onmessage=e=>{
            if(epoch!==sessionEpoch||!recording||processor!==worklet)return;
            if(e.data.level!==undefined){$('waveform').style.setProperty('--level',String(Math.max(.25,Math.min(1.25,e.data.level*8))));if(handsFree)hearHandsFree(e.data.level)}
            if(e.data.pcm){
                chunks.push(e.data.pcm);
                if(!speechFallback&&ws&&ws.readyState===WebSocket.OPEN&&ws.ready)ws.send(e.data.pcm);
            }
        };
        input.connect(worklet);worklet.connect(mute);mute.connect(ctx.destination);
        stream=acquired;source=input;processor=worklet;recordMute=mute;recording=true;handsFree=auto;heardSpeechAt=0;quietSince=0;
        acquired=null;input=null;mute=null;
        $('orb').classList.add('recording');$('waveform').classList.add('recording');
        $('voiceHeading').textContent=tr('Listening…');$('liveLabel').textContent='LISTENING';
        $('timer').hidden=false;recordStart=Date.now();$('timer').textContent='00:00';
        recordTimer=setInterval(()=>{$('timer').textContent='00:'+String(Math.min(59,Math.floor((Date.now()-recordStart)/1000))).padStart(2,'0')},250);
        $('stop').disabled=false;$('voiceStatus').textContent=tr('Listening…');
        maxTimer=setTimeout(()=>stopRecording(),speechFallback?29000:60000);
    }catch(e){
        if(epoch!==sessionEpoch)return;
        if(recording)releaseRecording();
        speechFallback=false;
        const failedSocket=ws;ws=null;try{failedSocket?.close()}catch{}
        $('liveLabel').textContent=tr('READY');
        $('voiceStatus').textContent='Microphone could not start. Try again.';
        note(e.message||'Microphone could not start.',true);
    }finally{
        if(acquired){
            try{input?.disconnect()}catch{}
            try{worklet?.disconnect()}catch{}
            try{mute?.disconnect()}catch{}
            acquired.getTracks().forEach(t=>t.stop());
        }
        if(epoch===sessionEpoch){startingRecording=false;if(!recording)$('mic').disabled=false}
    }
};
function flushRecording(port){
    return new Promise((resolve,reject)=>{
        function complete(){
            clearTimeout(timeout);
            port.removeEventListener('message',onMessage);
        }
        function onMessage(event){
            if(event.data?.flushed){complete();resolve()}
        }
        const timeout=setTimeout(()=>{
            complete();
            reject(Error('Recording ended unexpectedly.'));
        },1000);
        port.addEventListener('message',onMessage);
        try{port.postMessage('flush')}catch(error){complete();reject(error)}
    });
}
function releaseRecording(){
    recording=false;
    try{processor?.disconnect()}catch{}
    try{source?.disconnect()}catch{}
    try{recordMute?.disconnect()}catch{}
    stream?.getTracks().forEach(track=>track.stop());
    processor=null;source=null;stream=null;recordMute=null;
    clearTimeout(maxTimer);clearInterval(recordTimer);$('timer').hidden=true;$('stop').disabled=true;
    $('orb').classList.remove('recording');
    $('waveform').classList.remove('recording');
    $('voiceHeading').textContent=tr('Tap to speak');
    $('mic').disabled=false;
}
async function stopRecording(){
    if(!recording||stopping)return;handsFree=false;
    const session=sessionEpoch;
    const stopped=performance.now();
    stopping=true;
    try{
        $('stop').disabled=true;
        clearTimeout(maxTimer);clearInterval(recordTimer);$('timer').hidden=true;
        await flushRecording(processor.port);
        if(session!==sessionEpoch)return;
        releaseRecording();
        if(speechFallback){
            const epoch=speechEpoch;
            try{
                const blob=new Blob(chunks);
                if(blob.size>960000)throw Error('Recording exceeds 30 seconds.');
                const bytes=new Uint8Array(await blob.arrayBuffer());
                let binary='';
                for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
                const result=await api('agent/transcribe',{data:btoa(binary),language:'auto'});
                if(epoch===speechEpoch){$('instruction').value=result.transcript;$('voiceStatus').textContent='Review the transcript before sending.'}
            }catch(e){note(e.message,true)}finally{speechFallback=false;$('liveLabel').textContent=tr('READY')}
        }else if(ws&&ws.readyState===WebSocket.OPEN&&ws.ready){
            ws.voiceStoppedAt=stopped;
            ws.send(JSON.stringify({type:'end_audio'}));
            $('voiceHeading').textContent='Working on it';
            $('liveLabel').textContent='PROCESSING';
            $('cancelVoice').hidden=false;
            $('orb').classList.add('processing');
            $('liveProgress').textContent='Interpreting your request';watchVoiceReply(ws);
            $('voiceStatus').textContent='Checking your business records.';
            $('mic').disabled=true;
        }else{
            await queueAudio(chunks);
            $('voiceStatus').textContent='Recording ended.';
            $('liveLabel').textContent=tr('READY');
        }
    }catch(e){
        if(session!==sessionEpoch)return;
        if(recording)releaseRecording();
        speechFallback=false;
        clearVoicePreview();
        ws?.close();
        $('voiceStatus').textContent=e.message;
        note(e.message,true);
    }finally{
        if(session===sessionEpoch){chunks=[];stopping=false}
    }
}

$('stop').onclick=()=>stopRecording().catch(e=>{stopping=false;note(e.message,true)});$('homeMic').onclick=()=>{navigate('voice');$('mic').focus({preventScroll:true});$('mic').click()};window.addEventListener('online',()=>renderQueue().catch(()=>{}));window.addEventListener('offline',()=>renderQueue().catch(()=>{}));
$('briefing').onclick=async()=>{const b=$('briefing');b.disabled=true;$('briefingResult').textContent='Reviewing business signals…';try{const r=await api('agent/briefing',{});$('briefingResult').textContent=r.reply;showObservations($('briefingResult'),r.observations);rememberWorkflow(r.workflow)}catch(e){$('briefingResult').textContent=e.message}finally{b.disabled=false}};
$('clearMemory').onclick=async()=>{if(!confirm(tr('Clear remembered product and customer references? Business records remain unchanged.')))return;try{await api('agent/context/clear',{});note('Remembered context cleared.')}catch(e){note(e.message,true)}};
$('documentForm').onsubmit=async e=>{e.preventDefault();const file=$('invoiceImage').files[0];if(!file)return;if(!confirm(tr('Send this invoice image to the assistant for review? Only upload documents you are authorized to share.')))return;const b=e.target.querySelector('button');b.disabled=true;$('documentResult').textContent='Reviewing document…';try{if(file.size>2*1024*1024)throw Error('Choose an image up to 2 MiB.');if(!['image/jpeg','image/png','image/webp'].includes(file.type))throw Error('Choose JPEG, PNG or WebP.');const data=await new Promise((res,rej)=>{const reader=new FileReader();reader.onload=()=>res(String(reader.result).split(',')[1]);reader.onerror=rej;reader.readAsDataURL(file)});const r=await api('agent/document',{mime:file.type,data});const h=$('documentResult');h.replaceChildren();const heading=document.createElement('strong');heading.textContent='Extracted fields — verify against the original';h.append(heading);const info=document.createElement('p');info.textContent=[r.invoice.supplier,r.invoice.invoice_number,r.invoice.date,r.invoice.total].filter(Boolean).join(' · ');h.append(info);for(const line of r.invoice.lines){const d=document.createElement('div');d.className='row';d.textContent=[line.name,line.quantity,line.unit,line.amount].filter(Boolean).join(' · ');h.append(d)}for(const match of r.catalogue_review.lines||[]){const d=document.createElement('p');d.textContent=match.name+': '+(match.catalogue.ambiguous?'Needs manual matching':match.catalogue.matches[0]?.name||'No match');h.append(d)}for(const u of r.invoice.uncertainties||[]){const d=document.createElement('p');d.textContent='Check: '+u;h.append(d)}e.target.reset();rememberWorkflow(r.workflow)}catch(err){$('documentResult').textContent=err.message}finally{b.disabled=false}};
let installPrompt=null;
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();installPrompt=e});
$('install').onclick=async()=>{closeSheet('settings');if(installPrompt){await installPrompt.prompt();installPrompt=null}else $('installDialog').showModal()};$('closeInstall').onclick=()=>$('installDialog').close();
function net(){const p=$('cloud'),label=$('connectionLabel');for(const el of [p,label]){el.classList.toggle('offline',!navigator.onLine);el.classList.toggle('online',navigator.onLine&&cloud)}const status=!navigator.onLine?'Offline':cloud?'Assistant available':'Local workspace';$('cloudText').textContent=tr(status);label.lastElementChild.textContent=tr(status)}
window.addEventListener('online',()=>{net();refresh().catch(()=>{})});window.addEventListener('offline',net);
function lock(){sessionEpoch++;sessionRole=null;handsFree=false;if(wake.armed||wake.arming)wake.disarm();stateVersion=null;productLimit=customerLimit=100;clearVoicePreview();$('cancelVoice').hidden=true;stopping=false;startingRecording=false;replaying=null;speechEpoch++;speechFallback=false;ttsEpoch++;try{ttsNode?.stop()}catch{};sessionKey=null;$('engineeringDiagnostics').textContent='Load measured, shop-scoped statistics.';$('diagnosticsScope').textContent='';const oldSocket=ws;ws=null;try{oldSocket?.close()}catch{};if(recording){releaseRecording();chunks=[];$('timer').hidden=true;$('orb').classList.remove('recording','processing');$('waveform').classList.remove('recording');$('stop').disabled=true;$('mic').disabled=false}$('mic').disabled=false;$('orb').classList.remove('processing');for(const d of document.querySelectorAll('dialog[open]'))d.close();stopPlayback();$('receiptBody').replaceChildren();receiptReference='';$('currentWorkflow').replaceChildren();$('liveProgress').textContent='';workflows=[];alerts=null;$('documentResult').textContent='';$('briefingResult').textContent='';renderIntelligence();state={products:[],customers:[],sales:[],events:[],movements:[]};summary=null;telemetry=[];loaded=false;showDraft(null);render();$('transcript').replaceChildren();$('reply').textContent='';$('instruction').value='';$('queue').replaceChildren();$('queueCount').textContent='0 '+tr('Saved recordings');$('main').hidden=true;document.querySelector('.bottom-nav').hidden=true;$('authGate').hidden=false;$('logout').hidden=true}
async function enter(){const s=await api('session');sessionEpoch++;stateVersion=null;productLimit=customerLimit=100;sessionKey=s.shop_id+'-'+s.uid;sessionRole=s.role||'owner';$('authGate').hidden=true;$('main').hidden=false;document.querySelector('.bottom-nav').hidden=false;$('logout').hidden=!authRequired;await refresh();if(isOwner()&&!state.products.length&&!setupSkipped())navigate('setup');await renderQueue().catch(()=>{})}
$('loginForm').onsubmit=async e=>{e.preventDefault();const f=new FormData(e.target);const b=e.target.querySelector('button');b.disabled=true;$('authError').textContent='';try{if(admin.active()){await admin.login(f.get('email'),f.get('password'));e.target.reset();return}await api('login',{email:f.get('email'),password:f.get('password')});e.target.reset();await enter()}catch(err){$('authError').textContent=err.message}finally{b.disabled=false}};
$('logout').onclick=async()=>{if(recording||startingRecording||committing||$('command').dataset.busy){note('Finish the current operation before signing out.',true);return}try{await api('logout',{});location.reload()}catch(err){note(err.message,true)}};
document.querySelectorAll('[data-prompt]').forEach(b=>b.onclick=()=>{navigate('voice');$('instruction').value=tr(b.dataset.prompt);$('instruction').focus();});
function updateEstimate(){let total=0n;try{for(const row of $('items').querySelectorAll('.item')){const p=state.products.find(x=>x.id===row.querySelector('select').value),q=Number(row.querySelector('input').value);if(p&&Number.isSafeInteger(q)&&q>0){const basis=BigInt(p.basis);total+=(BigInt(p.price)*BigInt(q)+basis/2n)/basis}}$('saleEstimate').textContent=total<=1000000000000n?money(Number(total)):'Review required'}catch{$('saleEstimate').textContent=tr('Review required')}}
$('sale').addEventListener('input',updateEstimate);$('sale').addEventListener('change',updateEstimate);new MutationObserver(updateEstimate).observe($('items'),{childList:true,subtree:true});
// Platform admin sign-in and panel (static/admin.js); production only.
const admin=initAdmin({note});
// Stock page rows, Edit product sheet and low-stock alerts (static/stock.js). api() only posts; edits use PATCH.
async function apiPatch(path,body){const epoch=sessionEpoch;const r=await fetch('/api/'+path,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const j=await r.json().catch(()=>({}));if(epoch!==sessionEpoch)throw Error('Session changed.');if(r.status===401&&authRequired){lock();throw Error('Session expired. Sign in again.')}if(!r.ok)throw Error(typeof j.detail==='string'?j.detail:JSON.stringify(j.detail));return j}
initStock({api,patch:apiPatch,note,openSheet,closeSheet,money,tr,refresh:refreshLedger,getState:()=>state,isLoaded:()=>loaded,isOwner});
// First-run stock setup (static/setup.js); skipping is remembered per shop on this device.
function setupSkipped(){try{return localStorage.getItem('hisaab-setup-skipped:'+sessionKey)==='1'}catch{return false}}
initSetup({api,
 onDone:async count=>{await refresh();navigate('home');note(count+(count===1?' product added.':' products added.'))},
 onSkip:()=>{try{localStorage.setItem('hisaab-setup-skipped:'+sessionKey,'1')}catch{}navigate('home')}});
// Credit page, customer sheet, undo sale and header sign-out (static/credit.js).
initCredit({api,note,openSheet,closeSheet,money,tr,refresh:refreshLedger,getState:()=>state,isLoaded:()=>loaded,isOwner});
async function init(){initLocalization();navigate(location.hash.slice(1));showDraft(null);render();try{const c=await api('config');cloud=c.cloud_configured;$('wakeToggle').disabled=!cloud;$('wakeStatus').textContent=cloud?WAKE_MESSAGES.off:'Connect the assistant to use Hey Hisaab.';localSync=c.local_only===true;providerCaps=c.capabilities||{};$('speechFallbackActions').hidden=!providerCaps.speech;$('ttsActions').hidden=!providerCaps.tts;authRequired=!!c.authentication_required;admin.available(authRequired);if(authRequired){lock();if(!await admin.resume())try{await enter()}catch{}}else{await enter()}}catch(e){lock();$('authError').textContent='Server unavailable. Reconnect to securely open your workspace.';note('Server unavailable. Reconnect to open your workspace.',true)}net();if('serviceWorker'in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{})}
init().catch(e=>note(e.message,true));

window.addEventListener('hisaab-language-change',()=>{render();renderIntelligence();net();if(draft)showDraft(draft);if(voicePreview)renderVoicePreview(voicePreview);});

$('refreshDiagnostics').onclick=async()=>{const host=$('engineeringDiagnostics'),btn=$('refreshDiagnostics'),owner=sessionKey,epoch=sessionEpoch;btn.disabled=true;try{const d=await api('diagnostics');if(epoch!==sessionEpoch||owner!==sessionKey||$('authGate').hidden===false)return;host.replaceChildren();const rate=d.workflows.completion_rate;cardMetric(host,'Workflow completion',rate===null?'—':(rate*100).toFixed(1)+'%',d.workflows.samples+' recent workflows');for(const [key,label] of [['typed_and_agent','ADK'],['voice_first_audio','Voice first audio'],['voice_first_tool','Voice first tool'],['voice_context_load','Voice context load'],['voice_tool_work','Voice tool work'],['voice_preview','Voice preview'],['voice_draft_wait','Voice draft to turn completion'],['voice_draft_send','Voice draft release'],['voice_draft','Voice draft'],['speech_fallback','STT fallback']]){const g=d.latency[key];if(!g)continue;cardMetric(host,label+' P95',g.p95_ms===null?'—':Math.round(g.p95_ms)+' ms',g.samples+' samples');}cardMetric(host,'Tool errors',d.tools.errors,d.tools.samples+' recent tool calls');cardMetric(host,'Reported ADK tokens',d.reported_adk_token_counts.total_tokens??'—','Recent usage reports');cardMetric(host,'Cost / transaction','—','Billing reconciliation pending');$('diagnosticsScope').textContent=d.scope_note;}catch(e){host.textContent='Diagnostics unavailable or owner access required.';}finally{btn.disabled=false;}};

$('speechFallback').onclick=async()=>{if(recording||connecting||stopping||replaying||draft||$('command').dataset.busy)return;if(!confirm('Send a short recording to Google Speech-to-Text for transcript review? No transaction will be recorded.'))return;speechFallback=true;try{await $('mic').onclick();}finally{if(!recording)speechFallback=false;}};
$('readReply').onclick=async()=>{if(recording||stopping||connecting)return;const text=($('reply').dataset.latest||$('reply').textContent).trim();if(!text||text.length>1000){note('Choose a reply of at most 1000 characters.',true);return}try{await ensureAudio();stopPlayback();const epoch=ttsEpoch;const result=await api('agent/speak',{text,language:$('ttsLanguage').value});if(epoch!==ttsEpoch)return;const bytes=Uint8Array.from(atob(result.data),c=>c.charCodeAt(0));const audio=await ctx.decodeAudioData(bytes.buffer);if(epoch!==ttsEpoch)return;ttsNode=ctx.createBufferSource();ttsNode.buffer=audio;ttsNode.connect(ctx.destination);ttsNode.onended=()=>{if(epoch===ttsEpoch){ttsNode=null;$('mutePlayback').hidden=true;}};ttsNode.start();$('mutePlayback').hidden=false;}catch(e){note(e.message,true)}};
