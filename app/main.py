"""HTTP and websocket boundary; production is authenticated and fails closed."""
from typing import Literal
import asyncio, gzip, json, logging, os, uuid
from pathlib import Path
from fastapi import FastAPI, HTTPException, WebSocket, Request, Depends, Query
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, Response
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StrictInt, StrictBool, Field, ConfigDict
from starlette.concurrency import run_in_threadpool
from anyio import CapacityLimiter, to_thread
from anyio.lowlevel import RunVar
from app.core import Store, Conflict, TransactionBusy
from app.security import Security, COOKIE, SESSION_SECONDS, local_request_allowed
from app.auth_guard import LoginLimit
from hisaab_agent.provider import ai_configured
from app.observability import ObservabilityMiddleware,configure,shutdown,emit,shop_diagnostics
BASE=Path(__file__).resolve().parents[1]
log=logging.getLogger('hisaab')
try:
    from google.api_core.exceptions import FailedPrecondition
except ImportError:  # Local-only installs without the Google Cloud client libraries.
    class FailedPrecondition(Exception):
        pass
security=Security()
local_store=None if security.production else Store(os.environ.get('HISAAB_DB',str(BASE/'hisaab.sqlite3')))
app=FastAPI(title='Hisaab',docs_url=None if security.production else '/docs',redoc_url=None,openapi_url=None if security.production else '/openapi.json')
app.mount('/assets',StaticFiles(directory=BASE/'static'),name='assets')

@app.exception_handler(RequestValidationError)
async def validation_error(request,exc):
    # Never echo submitted fields (especially passwords) in validation responses.
    return JSONResponse({'detail':[{'loc':list(e['loc']),'msg':e['msg'],'type':e['type']} for e in exc.errors()]},status_code=422)


def mobile_bearer(request):
    value=request.headers.get('authorization','')
    if not value.startswith('Bearer ') or len(value)>8192:return None
    if request.headers.get('origin') or request.cookies.get(COOKIE):return None
    return value[7:] or None

@app.middleware('http')
async def perimeter(request:Request,call_next):
    rid=getattr(request.state,'request_id',None) or str(uuid.uuid4())
    if not security.production and not local_request_allowed(
        request.headers, browser_origin_required=request.method not in ('GET', 'HEAD', 'OPTIONS')
    ):
        return JSONResponse({'detail':'Local demo origin required'},status_code=403)
    limit=3*1024*1024 if request.url.path in ('/api/agent/document','/api/mobile/voice','/api/agent/transcribe') else 65536
    native_login=request.url.path=='/api/mobile/login' and not request.headers.get('origin') and not request.cookies.get(COOKIE)
    if request.method not in ('GET','HEAD','OPTIONS') and security.production and not (security.origin_ok(request.headers.get('origin')) or mobile_bearer(request) or native_login):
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
        emit('provider',operation='gateway',status='error')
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
    display_unit:str|None=Field(default=None,max_length=8)  # kg, g, l, ml, pcs, packet, box; None = default
    pack_size:str=Field(default='',max_length=20)
class ProductEdit(Input):
    # Only the fields sent are changed. Stock moves only through Receive stock.
    name:str|None=Field(default=None,min_length=1,max_length=120)
    price:StrictInt|None=None
    threshold:StrictInt|None=None
    display_unit:str|None=Field(default=None,max_length=8)
    pack_size:str|None=Field(default=None,max_length=20)
class Customer(Input):
    name:str=Field(min_length=1,max_length=120)
    credit_limit:StrictInt=0  # 0 means no credit limit.
    confirm_similar:StrictBool=False  # owner confirmed "new person" despite a similar existing name
class CustomerUpdate(Input):
    # Only the fields sent are changed (exclude_unset); the store validates values.
    name:str|None=Field(default=None,max_length=120)
    phone:str|None=Field(default=None,max_length=40)
    credit_limit:StrictInt|None=None
class CreditLimit(Input):
    credit_limit:StrictInt
class VoidSale(Input):
    reason:str=Field(min_length=1,max_length=200)
    request_id:str=Field(min_length=1,max_length=64)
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
    kind:Literal['repayment','restock']
    entity_id:str=Field(max_length=64)
    amount:StrictInt
class Command(Input):
    text:str=Field(min_length=1,max_length=4000)
class Document(Input):
    mime:str=Field(max_length=30)
    data:str=Field(max_length=2800000)
class Audio(Input):
    data:str=Field(max_length=2800000)
class Speech(Input):
    data:str=Field(max_length=1300000)
    language:str=Field(default='auto',max_length=32)
class SpokenReply(Input):
    text:str=Field(min_length=1,max_length=1000)
    language:str=Field(default='en-IN',max_length=16)
class NotificationDevice(Input):
    token:str=Field(min_length=20,max_length=4096)
class Login(Input):
    email:str=Field(min_length=3,max_length=254)
    password:str=Field(min_length=1,max_length=128)

def principal(request:Request):
    if not security.production: return None
    try: return security.authenticate(mobile_bearer(request) or request.cookies.get(COOKIE))
    except (PermissionError,Conflict): raise HTTPException(401,'Sign in required')
def store_for(p=Depends(principal)):
    return security.store_for(p) if security.production else local_store
def owner_store(p=Depends(principal)):
    if security.production and p.role!='owner':raise HTTPException(403,'Owner access required.')
    return security.store_for(p) if security.production else local_store

def call(fn,*args):
    try: return fn(*args)
    except Conflict as e: raise HTTPException(409,str(e))
    except TransactionBusy as exc:
        raise HTTPException(503, 'Records are busy. Check the outcome before retrying.') from exc

@app.get('/')
def home(): return FileResponse(BASE/'static/index.html')
@app.get('/manifest.webmanifest',include_in_schema=False)
def manifest(): return FileResponse(BASE/'static/manifest.webmanifest',media_type='application/manifest+json')
@app.get('/sw.js',include_in_schema=False)
def service_worker(): return FileResponse(BASE/'static/sw.js',media_type='application/javascript',headers={'Cache-Control':'no-cache','Service-Worker-Allowed':'/'})
@app.get('/healthz')
def health(): return {'status':'ok'}
@app.get('/api/config')
def config(): return {'cloud_configured':ai_configured(),'local_only':not security.production,'authentication_required':security.production,'capabilities':capabilities()}
@app.get('/api/localization/languages')
def localization_languages():
    from app.translations import cached_public,version
    # Public before sign-in, read-only. Disabled by default.
    if not security.production or os.getenv('HISAAB_TRANSLATION_PACKS')!='1':
        return {'version':version(),'languages':[]}
    try:return {'version':version(),'languages':cached_public(security.db)}
    except Exception:
        log.warning('Language pack index unavailable')
        return {'version':version(),'languages':[]}

@app.get('/api/localization/packs/{code}')
def localization_pack(code:str):
    from app.translations import cached_public,valid_code
    if not valid_code(code) or not security.production or os.getenv('HISAAB_TRANSLATION_PACKS')!='1':
        raise HTTPException(404,'Language pack unavailable')
    try:p=cached_public(security.db,code)
    except Exception:raise HTTPException(503,'Language pack unavailable')
    if p is None:raise HTTPException(404,'Language pack unavailable')
    return p

@app.get('/api/session')
def session(p=Depends(principal)): return {'authenticated':True,'shop_id':p.shop_id if p else 'local','uid':p.uid if p else 'local','role':p.role if p else 'owner'}
@app.post('/api/login')
def login(req:Login):
    if not security.production: raise HTTPException(400,'Local mode does not require sign-in')
    try: cookie=security.login(req.email,req.password)
    except LoginLimit: raise HTTPException(429,'Too many sign-in attempts. Try again shortly.',headers={'Retry-After':'300'})
    except PermissionError: raise HTTPException(401,'Sign-in failed')
    response=JSONResponse({'authenticated':True})
    response.set_cookie(COOKIE,cookie,max_age=SESSION_SECONDS,secure=True,httponly=True,samesite='strict',path='/')
    return response
@app.post('/api/mobile/login')
def mobile_login(req:Login,request:Request):
    if not security.production:raise HTTPException(400,'Mobile sign-in requires production configuration.')
    if request.headers.get('origin') or request.cookies.get(COOKIE):raise HTTPException(403,'Native client required')
    try:token=security.login(req.email,req.password)
    except LoginLimit:raise HTTPException(429,'Too many sign-in attempts. Try again shortly.',headers={'Retry-After':'300'})
    except PermissionError:raise HTTPException(401,'Sign-in failed')
    return {'token':token,'expires_in':SESSION_SECONDS}

@app.post('/api/mobile/voice')
async def mobile_voice(req:Audio,store=Depends(store_for)):
    if not ai_configured():raise HTTPException(503,'Assistant is not configured.')
    from hisaab_agent.mobile_voice import decode_recording,transcribe
    raw=call(decode_recording,req.data)
    if security.production:await run_in_threadpool(call,store.consume_ai_quota,'text',security.text_limit)
    try:
        transcript=await asyncio.wait_for(transcribe(raw),timeout=30)
    except Exception:raise HTTPException(502,'Voice transcription failed.')
    return {'transcript':transcript,'status':'review_transcript'}

@app.get('/api/capabilities')
def capabilities():
    from hisaab_agent.cloud_services import enabled
    return {k.lower():enabled(k) for k in ('SPEECH','TTS','DOCUMENT_AI','VISION','SEMANTIC','NOTIFICATIONS')}

@app.post('/api/agent/transcribe')
async def speech_fallback(req:Speech,store=Depends(store_for)):
    import time
    from hisaab_agent.cloud_services import enabled,pcm16,recognize,measured
    if not enabled('SPEECH'):raise HTTPException(503,'Speech fallback is not configured.')
    raw=call(pcm16,req.data)
    if security.production:await run_in_threadpool(call,store.consume_ai_quota,'speech',min(security.text_limit,30))
    start=time.perf_counter()
    try:
        result=await run_in_threadpool(recognize,raw,req.language)
    except Conflict as e:raise HTTPException(409,str(e))
    except Exception:
        await run_in_threadpool(measured,store,'chirp3',start,'failed')
        raise HTTPException(502,'Speech transcription failed.')
    await run_in_threadpool(measured,store,'chirp3',start,'ok')
    return result

@app.post('/api/agent/speak')
async def spoken_reply(req:SpokenReply,store=Depends(store_for)):
    import base64,time
    from hisaab_agent.cloud_services import enabled,speak,measured
    if not enabled('TTS'):raise HTTPException(503,'Speech synthesis is not configured.')
    if len(req.text.encode('utf-8'))>4500:raise HTTPException(400,'Shorten the text.')
    if security.production:await run_in_threadpool(call,store.consume_ai_quota,'tts',min(security.text_limit,30))
    start=time.perf_counter()
    try:audio=await run_in_threadpool(speak,req.text,req.language)
    except Conflict as e:raise HTTPException(409,str(e))
    except Exception:
        await run_in_threadpool(measured,store,'cloud_tts',start,'failed')
        raise HTTPException(502,'Speech synthesis failed.')
    await run_in_threadpool(measured,store,'cloud_tts',start,'ok')
    return {'mime':'audio/mpeg','data':base64.b64encode(audio).decode()}

@app.post('/api/notifications/register')
def register_device(req:NotificationDevice,p=Depends(principal)):
    from app.notifications import register
    from hisaab_agent.cloud_services import enabled
    if not security.production or not enabled('NOTIFICATIONS'):raise HTTPException(503,'Notifications are not configured.')
    return call(register,security.store_for(p),p,req.token)

@app.post('/api/notifications/unregister')
def unregister_device(req:NotificationDevice,p=Depends(principal)):
    from app.notifications import unregister
    if not security.production:raise HTTPException(503,'Notifications are not configured.')
    return call(unregister,security.store_for(p),p,req.token)

@app.post('/api/logout')
def logout(request:Request):
    token=mobile_bearer(request) or request.cookies.get(COOKIE)
    if security.production and token:
        try:security.revoke_session(token)
        except PermissionError:pass  # already expired or revoked
    response=JSONResponse({'authenticated':False})
    response.delete_cookie(COOKIE,path='/',secure=True,httponly=True,samesite='strict')
    return response
# Separate local full-snapshot admission from the default worker pool. Waiting
# requests stay asynchronous instead of occupying threads needed by sales/summary.
# RunVar gives each async runtime its own limiter (including test event loops).
_local_state_limiter = RunVar('local_state_limiter')

def _accepts_gzip(header):
    # Respect explicit q=0, even if a wildcard allows other codings.
    explicit = wildcard = None
    for part in header.split(','):
        pieces = [x.strip() for x in part.split(';')]
        if pieces[0].lower() not in ('gzip', '*'):
            continue
        q = 1.0
        for parameter in pieces[1:]:
            if parameter.startswith('q='):
                try:
                    q = float(parameter[2:])
                except ValueError:
                    q = 0
        allowed = 0 < q <= 1
        if pieces[0].lower() == 'gzip':
            explicit = allowed
        else:
            wildcard = allowed
    return bool(explicit if explicit is not None else wildcard)


def _state_response(store, version=None, compress=False):
    data = store.snapshot_changes(version) if version is not None else store.snapshot()
    response = JSONResponse(data)
    # Only the loopback demo, only bounded read responses, never auth/draft/agent/SSE.
    if compress and len(response.body) >= 1024:
        return Response(gzip.compress(response.body, compresslevel=1, mtime=0),
                        media_type='application/json',
                        headers={'Content-Encoding':'gzip', 'Vary':'Accept-Encoding, X-Hisaab-State-Version'})
    if isinstance(store, Store):
        response.headers['Vary'] = 'Accept-Encoding, X-Hisaab-State-Version'
    return response


@app.get('/api/state')
async def state(store=Depends(store_for), request: Request=None):
    if isinstance(store, Store):
        limiter = _local_state_limiter.get(None)
        if limiter is None:
            limiter = CapacityLimiter(2)
            _local_state_limiter.set(limiter)
        version = request.headers.get('x-hisaab-state-version') if request and not security.production else None
        if version is not None and len(version)>164:
            raise HTTPException(400,'Invalid state version.')
        compress = bool(request and not security.production and _accepts_gzip(request.headers.get('accept-encoding','')))
        return await to_thread.run_sync(_state_response, store, version, compress, limiter=limiter)
    # Firestore is unchanged: use the usual worker pool with no local SQLite limit.
    return await run_in_threadpool(_state_response, store)


@app.get('/api/catalogue/{kind}')
def catalogue_page(kind: Literal['products','customers'], limit: int=Query(100,ge=1,le=100),
                   after: str|None=Query(None,max_length=64), store=Depends(store_for)):
    return call(store.catalogue_page, kind, limit, after)
@app.get('/api/summary')
def summary(store=Depends(store_for), include_low_stock: bool=True):
    return store.summary(include_low_stock=include_low_stock)
@app.get('/api/diagnostics')
def diagnostics(p=Depends(principal)):
    if security.production and p.role!='owner':raise HTTPException(403,'Owner access required.')
    store=security.store_for(p) if security.production else local_store
    return shop_diagnostics(store.telemetry(),store.workflows())
@app.get('/api/telemetry')
def telemetry(store=Depends(store_for)): return store.telemetry()
@app.post('/api/products')
def product(req:Product,store=Depends(owner_store)): return call(store.add_product,req.name,req.unit,req.price,req.stock,req.threshold,req.display_unit,req.pack_size)
@app.patch('/api/products/{product_id}')
def edit_product(product_id:str,req:ProductEdit,store=Depends(owner_store)): return call(store.update_product,product_id,req.model_dump(exclude_none=True))
@app.post('/api/customers')
def customer(req:Customer,store=Depends(owner_store)):
    from app.names import similar_names
    if not req.confirm_similar:
        similar=similar_names(req.name,call(store.catalogue,'customers'))
        if similar:
            # Near-duplicates (Ramesh / Rameshh) are usually pronunciation slips: ask "Add anyway?".
            return JSONResponse({'detail':'Similar customer exists','similar':[c['name'] for c in similar]},status_code=409)
    return call(store.add_customer,req.name,req.credit_limit)
@app.patch('/api/customers/{customer_id}')
def update_customer(customer_id:str,req:CustomerUpdate,store=Depends(owner_store)):
    return call(store.update_customer,customer_id,req.model_dump(exclude_unset=True))
@app.delete('/api/customers/{customer_id}')
def delete_customer(customer_id:str,store=Depends(owner_store)): return call(store.delete_customer,customer_id)
@app.post('/api/customers/{customer_id}/limit')
def credit_limit(customer_id:str,req:CreditLimit,store=Depends(owner_store)): return call(store.set_credit_limit,customer_id,req.credit_limit)
@app.get('/api/customers/{customer_id}/ledger')
def customer_ledger(customer_id:str,store=Depends(store_for)):
    try: return call(store.customer_ledger,customer_id)
    except FailedPrecondition as exc:
        # Firestore raises FailedPrecondition while a composite index is missing or still building.
        log.warning('Customer ledger query failed with %s (Firestore composite index missing or building): %s',
                    type(exc).__name__, exc)
        raise HTTPException(503,'Customer history is being prepared. Try again in a few minutes.') from exc
@app.post('/api/sales/{sale_id}/void')
def void_sale(sale_id:str,req:VoidSale,store=Depends(owner_store)): return call(store.void_sale,sale_id,req.reason,req.request_id)
@app.post('/api/drafts')
def draft(req:Draft,store=Depends(store_for)): return call(store.prepare,req.model_dump())
@app.post('/api/drafts/{draft_id}/commit')
def commit(draft_id:str,req:Confirm,store=Depends(store_for)): return call(store.commit,draft_id,req.approved,req.confirmation_token)
@app.post('/api/drafts/{draft_id}/cancel')
def cancel(draft_id:str,req:Cancel,store=Depends(store_for)): return call(store.cancel,draft_id,req.confirmation_token)
@app.post('/api/movements/{kind}')
def movement(kind:str,req:Movement,store=Depends(owner_store)): return call(store.movement,kind,req.entity_id,req.amount,req.request_id,req.approved)
@app.post('/api/actions')
def prepare_action(req:Action,store=Depends(owner_store)):return call(store.prepare_action,req.kind,req.entity_id,req.amount)
@app.post('/api/actions/{draft_id}/commit')
def commit_action(draft_id:str,req:Confirm,store=Depends(owner_store)):return call(store.commit_action,draft_id,req.approved,req.confirmation_token)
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
    if not ai_configured():raise HTTPException(503,'Configure Gemini API key or Google Cloud project and ADC.')
    if security.production:await run_in_threadpool(call,store.consume_ai_quota,'text',security.text_limit)
    from hisaab_agent.proactive import generate_briefing
    try:return await asyncio.wait_for(generate_briefing(store),timeout=60)
    except Exception:raise HTTPException(502,'Agent briefing failed.')
@app.post('/api/agent/document')
async def document(req:Document,store=Depends(store_for)):
    if not ai_configured():raise HTTPException(503,'Configure Gemini API key or Google Cloud project and ADC.')
    from hisaab_agent.documents import decode_image,review_document
    raw=call(decode_image,req.data,req.mime)
    if security.production:await run_in_threadpool(call,store.consume_ai_quota,'text',security.text_limit)
    try:return await asyncio.wait_for(review_document(store,raw,req.mime),timeout=60)
    except Exception:raise HTTPException(502,'Document review failed.')
async def authorize_command(text, store):
    from hisaab_agent.quick_reports import quick_report

    if not text.strip():
        raise HTTPException(400, 'Enter a valid instruction.')
    if quick_report(text) is not None:
        return
    if not ai_configured():
        raise HTTPException(503, 'Configure Gemini API key or Google Cloud project and ADC to enable ADK.')
    if security.production:
        await run_in_threadpool(call, store.consume_ai_quota, 'text', security.text_limit)


@app.post('/api/agent/command')
async def command(req: Command, store=Depends(store_for)):
    await authorize_command(req.text, store)
    from hisaab_agent.agent import run_command
    try:
        return await asyncio.wait_for(run_command(store, req.text), timeout=60)
    except TimeoutError:
        raise HTTPException(504, 'Assistant timed out. Try a shorter request or use manual entry.')
    except Exception:
        log.warning('Assistant request failed')
        raise HTTPException(502, 'Assistant could not complete this request.')


@app.post('/api/agent/command/stream')
async def stream_command(req: Command, store=Depends(store_for)):
    await authorize_command(req.text, store)
    from hisaab_agent.progress import workflow_events

    async def body():
        from contextlib import aclosing

        async with aclosing(workflow_events(store, req.text)) as events:
            async for event in events:
                yield json.dumps(event, ensure_ascii=False) + '\n'

    return StreamingResponse(body(), media_type='application/x-ndjson',
                             headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})


@app.websocket('/ws/live')
async def live(ws:WebSocket):
    if not security.production and not local_request_allowed(ws.headers, browser_origin_required=True):
        await ws.close(code=1008);return
    if security.production:
        bearer=mobile_bearer(ws)
        if not (security.origin_ok(ws.headers.get('origin')) or bearer):
            await ws.close(code=1008);return
        try:
            p=await run_in_threadpool(security.authenticate,bearer or ws.cookies.get(COOKIE))
            store=security.store_for(p)
            await run_in_threadpool(store.consume_ai_quota,'live',security.live_limit)
        except (PermissionError,Conflict):
            await ws.close(code=1008);return
    else: store=local_store
    if not ai_configured():
        await ws.accept(); await ws.send_json({'type':'error','text':'Gemini credentials not configured.'}); await ws.close(); return
    from app.live import bridge
    async def recheck():
        if not security.production:return
        while True:
            await asyncio.sleep(30)
            try:
                current=await run_in_threadpool(security.authenticate,bearer or ws.cookies.get(COOKIE))
                if current!=p:raise PermissionError()
            except Exception:
                return
    async def guarded_bridge():
        if not security.production:return await bridge(ws,store)
        tasks=[asyncio.create_task(bridge(ws,store)),asyncio.create_task(recheck())]
        try:
            done,_=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            if tasks[1] in done:
                tasks[0].cancel();await asyncio.gather(tasks[0],return_exceptions=True)
                try:await ws.close(code=1008)
                except Exception:pass
            else:tasks[0].result()
        finally:
            for task in tasks:task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
    try: await asyncio.wait_for(guarded_bridge(),timeout=300)
    except asyncio.TimeoutError:
        try: await ws.close(code=1000)
        except Exception: pass

@app.on_event('startup')
def start_observability():
    configure();emit('startup')

@app.on_event('shutdown')
def stop_observability():
    emit('shutdown');shutdown()

from app.admin import router as admin_router; app.include_router(admin_router)  # platform admin (app/admin.py)
app.add_middleware(ObservabilityMiddleware)
