import os
from pathlib import Path
from fastapi import FastAPI,HTTPException,WebSocket
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,StrictInt,StrictBool
from app.core import Store,Conflict
BASE=Path(__file__).resolve().parents[1]
store=Store(os.environ.get('HISAAB_DB',str(BASE/'hisaab.sqlite3')))
app=FastAPI(title='Hisaab')
app.mount('/assets',StaticFiles(directory=BASE/'static'),name='assets')
class Product(BaseModel):
    name:str
    unit:str
    price:StrictInt
    stock:StrictInt
    threshold:StrictInt
class Customer(BaseModel):
    name:str
    credit_limit:StrictInt
class Item(BaseModel):
    product_id:str
    quantity:StrictInt
class Draft(BaseModel):
    customer_id:str|None=None
    items:list[Item]
    cash_paise:StrictInt|None=None
class Confirm(BaseModel):
    approved:StrictBool
    confirmation_token:str
class Cancel(BaseModel):
    confirmation_token:str
class Movement(BaseModel):
    entity_id:str
    amount:StrictInt
    request_id:str
    approved:StrictBool
class Command(BaseModel):
    text:str
def call(fn,*args):
    try: return fn(*args)
    except Conflict as e: raise HTTPException(409,str(e))
@app.get('/')
def home(): return FileResponse(BASE/'static/index.html')
@app.get('/manifest.webmanifest',include_in_schema=False)
def manifest(): return FileResponse(BASE/'static/manifest.webmanifest',media_type='application/manifest+json')
@app.get('/sw.js',include_in_schema=False)
def service_worker(): return FileResponse(BASE/'static/sw.js',media_type='application/javascript',headers={'Cache-Control':'no-cache','Service-Worker-Allowed':'/'})
@app.get('/api/config')
def config(): return {'cloud_configured':bool(os.getenv('GOOGLE_CLOUD_PROJECT')),'local_only':True}
@app.get('/api/state')
def state(): return store.snapshot()
@app.get('/api/summary')
def summary(): return store.summary()
@app.get('/api/telemetry')
def telemetry(): return store.telemetry()
@app.post('/api/products')
def product(req:Product): return call(store.add_product,req.name,req.unit,req.price,req.stock,req.threshold)
@app.post('/api/customers')
def customer(req:Customer): return call(store.add_customer,req.name,req.credit_limit)
@app.post('/api/drafts')
def draft(req:Draft): return call(store.prepare,req.model_dump())
@app.post('/api/drafts/{draft_id}/commit')
def commit(draft_id:str,req:Confirm): return call(store.commit,draft_id,req.approved,req.confirmation_token)
@app.post('/api/drafts/{draft_id}/cancel')
def cancel(draft_id:str,req:Cancel): return call(store.cancel,draft_id,req.confirmation_token)
@app.post('/api/movements/{kind}')
def movement(kind:str,req:Movement): return call(store.movement,kind,req.entity_id,req.amount,req.request_id,req.approved)
@app.post('/api/agent/command')
async def command(req:Command):
    if not os.getenv('GOOGLE_CLOUD_PROJECT'): raise HTTPException(503,'Configure Google Cloud project and ADC to enable ADK.')
    if not req.text.strip() or len(req.text)>4000: raise HTTPException(400,'Enter a valid instruction.')
    from hisaab_agent.agent import run_command
    try: return await run_command(store,req.text)
    except Exception: raise HTTPException(502,'ADK request failed. Check cloud configuration and model access.')
@app.websocket('/ws/live')
async def live(ws:WebSocket):
    if not os.getenv('GOOGLE_CLOUD_PROJECT'):
        await ws.accept(); await ws.send_json({'type':'error','text':'Google Cloud credentials/project not configured.'}); await ws.close(); return
    from app.live import bridge
    await bridge(ws,store)
