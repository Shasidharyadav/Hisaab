"""Separate PRIVATE Cloud Run service. Never mount this worker in the public API.

Cloud Run IAM validates Cloud Tasks' OIDC identity. One configured shop per worker.
No public billing action or caller-selected tenant. Daily claim prevents duplicate
briefings; ambiguous provider failures are not retried automatically.
"""
import datetime as dt,os
from fastapi import FastAPI,HTTPException,Request
from pydantic import BaseModel,ConfigDict
from scripts.run_proactive import run
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
class Daily(BaseModel):
    model_config=ConfigDict(extra='forbid')
    day:dt.date

@app.post('/daily')
async def daily(req:Daily,request:Request):
    if os.getenv('HISAAB_PRIVATE_WORKER')!='1' or not os.getenv('HISAAB_WORKER_SHOP'):raise HTTPException(503,'Private worker disabled.')
    from google.oauth2 import id_token
    from google.auth.transport.requests import Request as GoogleRequest
    from starlette.concurrency import run_in_threadpool
    audience=os.getenv('HISAAB_WORKER_AUDIENCE');expected=os.getenv('HISAAB_WORKER_INVOKER')
    header=request.headers.get('authorization','')
    if not audience or not expected or not header.startswith('Bearer '):raise HTTPException(403,'Invoker not authorized.')
    try:claims=await run_in_threadpool(id_token.verify_oauth2_token,header[7:],GoogleRequest(),audience)
    except Exception:raise HTTPException(403,'Invoker not authorized.')
    if claims.get('email')!=expected or claims.get('email_verified') is not True:raise HTTPException(403,'Invoker not authorized.')
    today=dt.datetime.now(dt.timezone.utc).date()
    if req.day!=today:raise HTTPException(400,'Task is stale.')
    result=await run(os.environ['HISAAB_WORKER_SHOP'])
    return {'status':'processed' if result else 'already_claimed'}
