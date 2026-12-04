"""HTTP and websocket boundary; production is authenticated and fails closed."""
import asyncio, json, logging, os, uuid
from pathlib import Path
from fastapi import FastAPI, HTTPException, WebSocket, Request, Depends
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StrictInt, StrictBool, Field, ConfigDict
from starlette.concurrency import run_in_threadpool
from app.core import Store, Conflict
from app.security import Security, COOKIE, SESSION_SECONDS
BASE=Path(__file__).resolve().parents[1]
log=logging.getLogger('hisaab')
security=Security()
local_store=None if security.production else Store(os.environ.get('HISAAB_DB',str(BASE/'hisaab.sqlite3')))
app=FastAPI(title='Hisaab',docs_url=None if security.production else '/docs',redoc_url=None,openapi_url=None if security.production else '/openapi.json')
app.mount('/assets',StaticFiles(directory=BASE/'static'),name='assets')

@app.exception_handler(RequestValidationError)
async def validation_error(request,exc):
    # Never echo submitted fields (especially passwords) in validation responses.
    return JSONResponse({'detail':[{'loc':list(e['loc']),'msg':e['msg'],'type':e['type']} for e in exc.errors()]},status_code=422)


@app.middleware('http')
async def perimeter(request:Request,call_next):
    rid=str(uuid.uuid4())
    limit=3*1024*1024 if request.url.path=='/api/agent/document' else 65536
    if request.method not in ('GET','HEAD','OPTIONS') and security.production and not security.origin_ok(request.headers.get('origin')):
        return JSONResponse({'detail':'Invalid origin'},status_code=403)
    if request.method not in ('GET','HEAD','OPTIONS'):
        try:
            length=int(request.headers.get('content-length','0'))
            if length<0 or length>limit: return JSONResponse({'detail':'Request too large'},status_code=413)
        except ValueError: return JSONResponse({'detail':'Invalid request'},status_code=400)
        # Bound actual bytes, including chunked requests, before validation.
        data=bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data)>limit: return JSONResponse({'detail':'Request too large'},status_code=413)
        request._body=bytes(data)
    try: response=await call_next(request)
    except Exception:
        log.exception('request failed id=%s route=%s',rid,request.url.path)
        response=JSONResponse({'detail':'Request failed','request_id':rid},status_code=500)
    response.headers['X-Request-ID']=rid
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Permissions-Policy']='microphone=(self), camera=(), geolocation=()'
    if request.url.path.startswith('/api/'): response.headers['Cache-Control']='no-store'
    if security.production:
        response.headers['Strict-Transport-Security']='max-age=31536000'
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' "+security.origin.replace('https://','wss://')+"; worker-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
    return response

class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')
class Product(Input):
    name:str=Field(min_length=1,max_length=120)
    unit:str=Field(max_length=8)
    price:StrictInt
    stock:StrictInt
    threshold:StrictInt
class Customer(Input):
    name:str=Field(min_length=1,max_length=120)
    credit_limit:StrictInt
class Item(Input):
    product_id:str=Field(min_length=1,max_length=64)
    quantity:StrictInt
class Draft(Input):
    customer_id:str|None=Field(default=None,max_length=64)
    items:list[Item]=Field(min_length=1,max_length=100)
    cash_paise:StrictInt|None=None
class Confirm(Input):
    approved:StrictBool
    confirmation_token:str=Field(min_length=1,max_length=128)
class Cancel(Input):
    confirmation_token:str=Field(min_length=1,max_length=128)
class Movement(Input):
    entity_id:str=Field(max_length=64)
    amount:StrictInt
    request_id:str=Field(max_length=64)
    approved:StrictBool
class Action(Input):
    kind:str=Field(pattern='^(repayment|restock)
    text:str=Field(min_length=1,max_length=4000)
class Document(Input):
    mime:str=Field(max_length=30)
    data:str=Field(max_length=2800000)
class Login(Input):
    email:str=Field(min_length=3,max_length=254)
    password:str=Field(min_length=1,max_length=128)

def principal(request:Request):
    if not security.production: return None
    try: return security.authenticate(request.cookies.get(COOKIE))
    except (PermissionError,Conflict): raise HTTPException(401,'Sign in required')
def store_for(p=Depends(principal)):
    return security.store_for(p) if security.production else local_store
def call(fn,*args):
    try: return fn(*args)
    except Conflict as e: raise HTTPException(409,str(e))

@app.get('/')
def home(): return FileResponse(BASE/'static/index.html')
@app.get('/manifest.webmanifest',include_in_schema=False)
def manifest(): return FileResponse(BASE/'static/manifest.webmanifest',media_type='application/manifest+json')
@app.get('/sw.js',include_in_schema=False)
def service_worker(): return FileResponse(BASE/'static/sw.js',media_type='application/javascript',headers={'Cache-Control':'no-cache','Service-Worker-Allowed':'/'})
@app.get('/healthz')
def health(): return {'status':'ok'}
@app.get('/api/config')
def config(): return {'cloud_configured':bool(os.getenv('GOOGLE_CLOUD_PROJECT')),'local_only':not security.production,'authentication_required':security.production}
@app.get('/api/session')
def session(p=Depends(principal)): return {'authenticated':True,'shop_id':p.shop_id if p else 'local','uid':p.uid if p else 'local','role':p.role if p else 'owner'}
@app.post('/api/login')
def login(req:Login):
    if not security.production: raise HTTPException(400,'Local mode does not require sign-in')
    try: cookie=security.login(req.email,req.password)
    except PermissionError: raise HTTPException(401,'Sign-in failed')
    response=JSONResponse({'authenticated':True})
    response.set_cookie(COOKIE,cookie,max_age=SESSION_SECONDS,secure=True,httponly=True,samesite='strict',path='/')
    return response
@app.post('/api/logout')
def logout():
    response=JSONResponse({'authenticated':False})
    response.delete_cookie(COOKIE,path='/',secure=True,httponly=True,samesite='strict')
    return response
@app.get('/api/state')
def state(store=Depends(store_for)): return store.snapshot()
@app.get('/api/summary')
def summary(store=Depends(store_for)): return store.summary()
@app.get('/api/telemetry')
def telemetry(store=Depends(store_for)): return store.telemetry()
@app.post('/api/products')
def product(req:Product,store=Depends(store_for)): return call(store.add_product,req.name,req.unit,req.price,req.stock,req.threshold)
@app.post('/api/customers')
def customer(req:Customer,store=Depends(store_for)): return call(store.add_customer,req.name,req.credit_limit)
@app.post('/api/drafts')
def draft(req:Draft,store=Depends(store_for)): return call(store.prepare,req.model_dump())
@app.post('/api/drafts/{draft_id}/commit')
def commit(draft_id:str,req:Confirm,store=Depends(store_for)): return call(store.commit,draft_id,req.approved,req.confirmation_token)
@app.post('/api/drafts/{draft_id}/cancel')
def cancel(draft_id:str,req:Cancel,store=Depends(store_for)): return call(store.cancel,draft_id,req.confirmation_token)
@app.post('/api/movements/{kind}')
def movement(kind:str,req:Movement,store=Depends(store_for)): return call(store.movement,kind,req.entity_id,req.amount,req.request_id,req.approved)
@app.post('/api/actions')
def prepare_action(req:Action,store=Depends(store_for)):return call(store.prepare_action,req.kind,req.entity_id,req.amount)
@app.post('/api/actions/{draft_id}/commit')
def commit_action(draft_id:str,req:Confirm,store=Depends(store_for)):return call(store.commit_action,draft_id,req.approved,req.confirmation_token)
@app.post('/api/actions/{draft_id}/cancel')
def cancel_action(draft_id:str,req:Cancel,store=Depends(store_for)):return call(store.cancel_action,draft_id,req.confirmation_token)
@app.get('/api/agent/workflows')
def workflows(store=Depends(store_for)):return store.workflows()
@app.get('/api/agent/context')
def agent_context(store=Depends(store_for)):return store.load_agent_context()
@app.post('/api/agent/context/clear')
def clear_context(store=Depends(store_for)):
    store.clear_agent_context();return {'status':'cleared'}
@app.get('/api/agent/alerts')
def alerts(store=Depends(store_for)):
    from hisaab_agent.tools import ToolRegistry
    return ToolRegistry(store,read_only=True).invoke('get_business_alerts',{})
@app.get('/api/agent/briefing')
def latest_briefing(store=Depends(store_for)):return store.latest_briefing()
@app.post('/api/agent/briefing')
async def briefing(store=Depends(store_for)):
    if not os.getenv('GOOGLE_CLOUD_PROJECT'):raise HTTPException(503,'Configure Google Cloud project and ADC.')
    if security.production:await run_in_threadpool(call,store.consume_ai_quota,'text',security.text_limit)
    from hisaab_agent.proactive import generate_briefing
    try:return await asyncio.wait_for(generate_briefing(store),timeout=60)
    except Exception:raise HTTPException(502,'Agent briefing failed.')
@app.post('/api/agent/document')
async def document(req:Document,store=Depends(store_for)):
    if not os.getenv('GOOGLE_CLOUD_PROJECT'):raise HTTPException(503,'Configure Google Cloud project and ADC.')
    from hisaab_agent.documents import decode_image,review_document
    raw=call(decode_image,req.data,req.mime)
    if security.production:await run_in_threadpool(call,store.consume_ai_quota,'text',security.text_limit)
    try:return await asyncio.wait_for(review_document(store,raw,req.mime),timeout=60)
    except Exception:raise HTTPException(502,'Document review failed.')
@app.post('/api/agent/command')
async def command(req:Command,store=Depends(store_for)):
    if not os.getenv('GOOGLE_CLOUD_PROJECT'): raise HTTPException(503,'Configure Google Cloud project and ADC to enable ADK.')
    if not req.text.strip(): raise HTTPException(400,'Enter a valid instruction.')
    if security.production:
        await run_in_threadpool(call,store.consume_ai_quota,'text',security.text_limit)
    from hisaab_agent.agent import run_command
    try: return await asyncio.wait_for(run_command(store,req.text),timeout=60)
    except Exception:
        log.warning('ADK request failed')
        raise HTTPException(502,'ADK request failed. Check cloud configuration and model access.')
@app.post('/api/agent/command/stream')
async def stream_command(req:Command,store=Depends(store_for)):
    if not os.getenv('GOOGLE_CLOUD_PROJECT'):raise HTTPException(503,'Assistant is not configured.')
    if not req.text.strip():raise HTTPException(400,'Enter a valid instruction.')
    if security.production:await run_in_threadpool(call,store.consume_ai_quota,'text',security.text_limit)
    from hisaab_agent.progress import workflow_events
    async def body():
        async for event in workflow_events(store,req.text):
            yield json.dumps(event,ensure_ascii=False)+'\n'
    return StreamingResponse(body(),media_type='application/x-ndjson',headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})
@app.websocket('/ws/live')
async def live(ws:WebSocket):
    if security.production:
        if not security.origin_ok(ws.headers.get('origin')):
            await ws.close(code=1008);return
        try:
            p=await run_in_threadpool(security.authenticate,ws.cookies.get(COOKIE))
            store=security.store_for(p)
            await run_in_threadpool(store.consume_ai_quota,'live',security.live_limit)
        except (PermissionError,Conflict):
            await ws.close(code=1008);return
    else: store=local_store
    if not os.getenv('GOOGLE_CLOUD_PROJECT'):
        await ws.accept(); await ws.send_json({'type':'error','text':'Google Cloud credentials/project not configured.'}); await ws.close(); return
    from app.live import bridge
    try: await asyncio.wait_for(bridge(ws,store),timeout=300)
    except asyncio.TimeoutError:
        try: await ws.close(code=1000)
        except Exception: pass
)
    entity_id:str=Field(max_length=64)
    amount:StrictInt
class Command(Input):
    text:str=Field(min_length=1,max_length=4000)
class Document(Input):
    mime:str=Field(max_length=30)
    data:str=Field(max_length=2800000)
class Login(Input):
    email:str=Field(min_length=3,max_length=254)
    password:str=Field(min_length=1,max_length=128)

def principal(request:Request):
    if not security.production: return None
    try: return security.authenticate(request.cookies.get(COOKIE))
    except (PermissionError,Conflict): raise HTTPException(401,'Sign in required')
def store_for(p=Depends(principal)):
    return security.store_for(p) if security.production else local_store
def call(fn,*args):
    try: return fn(*args)
    except Conflict as e: raise HTTPException(409,str(e))

@app.get('/')
def home(): return FileResponse(BASE/'static/index.html')
@app.get('/manifest.webmanifest',include_in_schema=False)
def manifest(): return FileResponse(BASE/'static/manifest.webmanifest',media_type='application/manifest+json')
@app.get('/sw.js',include_in_schema=False)
def service_worker(): return FileResponse(BASE/'static/sw.js',media_type='application/javascript',headers={'Cache-Control':'no-cache','Service-Worker-Allowed':'/'})
@app.get('/healthz')
def health(): return {'status':'ok'}
@app.get('/api/config')
def config(): return {'cloud_configured':bool(os.getenv('GOOGLE_CLOUD_PROJECT')),'local_only':not security.production,'authentication_required':security.production}
@app.get('/api/session')
def session(p=Depends(principal)): return {'authenticated':True,'shop_id':p.shop_id if p else 'local','uid':p.uid if p else 'local','role':p.role if p else 'owner'}
@app.post('/api/login')
def login(req:Login):
    if not security.production: raise HTTPException(400,'Local mode does not require sign-in')
    try: cookie=security.login(req.email,req.password)
    except PermissionError: raise HTTPException(401,'Sign-in failed')
    response=JSONResponse({'authenticated':True})
    response.set_cookie(COOKIE,cookie,max_age=SESSION_SECONDS,secure=True,httponly=True,samesite='strict',path='/')
    return response
@app.post('/api/logout')
def logout():
    response=JSONResponse({'authenticated':False})
    response.delete_cookie(COOKIE,path='/',secure=True,httponly=True,samesite='strict')
    return response
@app.get('/api/state')
def state(store=Depends(store_for)): return store.snapshot()
@app.get('/api/summary')
def summary(store=Depends(store_for)): return store.summary()
@app.get('/api/telemetry')
def telemetry(store=Depends(store_for)): return store.telemetry()
@app.post('/api/products')
def product(req:Product,store=Depends(store_for)): return call(store.add_product,req.name,req.unit,req.price,req.stock,req.threshold)
@app.post('/api/customers')
def customer(req:Customer,store=Depends(store_for)): return call(store.add_customer,req.name,req.credit_limit)
@app.post('/api/drafts')
def draft(req:Draft,store=Depends(store_for)): return call(store.prepare,req.model_dump())
@app.post('/api/drafts/{draft_id}/commit')
def commit(draft_id:str,req:Confirm,store=Depends(store_for)): return call(store.commit,draft_id,req.approved,req.confirmation_token)
@app.post('/api/drafts/{draft_id}/cancel')
def cancel(draft_id:str,req:Cancel,store=Depends(store_for)): return call(store.cancel,draft_id,req.confirmation_token)
@app.post('/api/movements/{kind}')
def movement(kind:str,req:Movement,store=Depends(store_for)): return call(store.movement,kind,req.entity_id,req.amount,req.request_id,req.approved)
@app.post('/api/actions/{draft_id}/commit')
def commit_action(draft_id:str,req:Confirm,store=Depends(store_for)):return call(store.commit_action,draft_id,req.approved,req.confirmation_token)
@app.post('/api/actions/{draft_id}/cancel')
def cancel_action(draft_id:str,req:Cancel,store=Depends(store_for)):return call(store.cancel_action,draft_id,req.confirmation_token)
@app.get('/api/agent/workflows')
def workflows(store=Depends(store_for)):return store.workflows()
@app.get('/api/agent/context')
def agent_context(store=Depends(store_for)):return store.load_agent_context()
@app.post('/api/agent/context/clear')
def clear_context(store=Depends(store_for)):
    store.clear_agent_context();return {'status':'cleared'}
@app.get('/api/agent/alerts')
def alerts(store=Depends(store_for)):
    from hisaab_agent.tools import ToolRegistry
    return ToolRegistry(store,read_only=True).invoke('get_business_alerts',{})
@app.get('/api/agent/briefing')
def latest_briefing(store=Depends(store_for)):return store.latest_briefing()
@app.post('/api/agent/briefing')
async def briefing(store=Depends(store_for)):
    if not os.getenv('GOOGLE_CLOUD_PROJECT'):raise HTTPException(503,'Configure Google Cloud project and ADC.')
    if security.production:await run_in_threadpool(call,store.consume_ai_quota,'text',security.text_limit)
    from hisaab_agent.proactive import generate_briefing
    try:return await asyncio.wait_for(generate_briefing(store),timeout=60)
    except Exception:raise HTTPException(502,'Agent briefing failed.')
@app.post('/api/agent/document')
async def document(req:Document,store=Depends(store_for)):
    if not os.getenv('GOOGLE_CLOUD_PROJECT'):raise HTTPException(503,'Configure Google Cloud project and ADC.')
    from hisaab_agent.documents import decode_image,review_document
    raw=call(decode_image,req.data,req.mime)
    if security.production:await run_in_threadpool(call,store.consume_ai_quota,'text',security.text_limit)
    try:return await asyncio.wait_for(review_document(store,raw,req.mime),timeout=60)
    except Exception:raise HTTPException(502,'Document review failed.')
@app.post('/api/agent/command')
async def command(req:Command,store=Depends(store_for)):
    if not os.getenv('GOOGLE_CLOUD_PROJECT'): raise HTTPException(503,'Configure Google Cloud project and ADC to enable ADK.')
    if not req.text.strip(): raise HTTPException(400,'Enter a valid instruction.')
    if security.production:
        await run_in_threadpool(call,store.consume_ai_quota,'text',security.text_limit)
    from hisaab_agent.agent import run_command
    try: return await asyncio.wait_for(run_command(store,req.text),timeout=60)
    except Exception:
        log.warning('ADK request failed')
        raise HTTPException(502,'ADK request failed. Check cloud configuration and model access.')
@app.websocket('/ws/live')
async def live(ws:WebSocket):
    if security.production:
        if not security.origin_ok(ws.headers.get('origin')):
            await ws.close(code=1008);return
        try:
            p=await run_in_threadpool(security.authenticate,ws.cookies.get(COOKIE))
            store=security.store_for(p)
            await run_in_threadpool(store.consume_ai_quota,'live',security.live_limit)
        except (PermissionError,Conflict):
            await ws.close(code=1008);return
    else: store=local_store
    if not os.getenv('GOOGLE_CLOUD_PROJECT'):
        await ws.accept(); await ws.send_json({'type':'error','text':'Google Cloud credentials/project not configured.'}); await ws.close(); return
    from app.live import bridge
    try: await asyncio.wait_for(bridge(ws,store),timeout=300)
    except asyncio.TimeoutError:
        try: await ws.close(code=1000)
        except Exception: pass
