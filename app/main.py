import os
from pathlib import Path
from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.responses import FileResponse
from pydantic import BaseModel, StrictInt, StrictBool
from app.core import Store, Conflict
BASE=Path(__file__).resolve().parents[1]
store=Store(os.environ.get('HISAAB_DB',str(BASE/'demo.sqlite3')))
app=FastAPI(title='Hisaab local prototype')
class Item(BaseModel):
    product_id:str
    quantity:StrictInt
class Draft(BaseModel):
    customer_id:str
    items:list[Item]
    cash_paise:StrictInt
class Confirm(BaseModel):
    approved:StrictBool
@app.get('/')
def home(): return FileResponse(BASE/'static/index.html')
@app.get('/api/state')
def state(): return store.snapshot()
@app.post('/api/drafts')
def draft(req:Draft):
    try: return store.prepare(req.model_dump() if hasattr(req,'model_dump') else req.dict())
    except Conflict as e: raise HTTPException(409,str(e))
@app.post('/api/drafts/{draft_id}/commit')
def commit(draft_id:str,req:Confirm):
    try: return store.commit(draft_id,req.approved)
    except Conflict as e: raise HTTPException(409,str(e))
@app.websocket('/ws/live')
async def live(ws:WebSocket):
    from app.live import bridge
    await bridge(ws,store)
