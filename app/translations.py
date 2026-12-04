"""Public, read-only language packs. Paid calls run only in the operator publisher."""
import hashlib
import json
import re
from pathlib import Path
from functools import lru_cache
from threading import Lock
from time import monotonic
from collections import OrderedDict

ROOT=Path(__file__).resolve().parents[1]
CODE=re.compile(r'^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}$',re.ASCII)
COLLECTION='ui_translation_versions'
MAX_PACK_BYTES=256*1024

def valid_code(code):
    return isinstance(code,str) and len(code)<=32 and CODE.fullmatch(code) is not None

@lru_cache(maxsize=1)
def source():
    arb=json.loads((ROOT/'mobile/lib/l10n/app_en.arb').read_text(encoding='utf-8'))
    values=[v for k,v in arb.items() if not k.startswith('@')]
    assert len(values)==len(set(values)) and all(isinstance(v,str) and v for v in values)
    return tuple(values)

@lru_cache(maxsize=1)
def version():
    return hashlib.sha256(json.dumps(source(),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def valid_messages(messages):
    return (isinstance(messages,dict) and set(messages)==set(source())
        and all(isinstance(v,str) and v.strip() and len(v)<=1000 and not any(ord(c)<32 and c not in '\n\t' for c in v) for v in messages.values())
        and len(json.dumps(messages,ensure_ascii=False).encode())<=MAX_PACK_BYTES)

def pack_ref(db,code):
    if not valid_code(code):raise ValueError('Invalid language code')
    return db.collection(COLLECTION).document(version()).collection('packs').document(code)

def read_pack(db,code):
    if not valid_code(code):return None
    doc=pack_ref(db,code).get()
    if not doc.exists:return None
    p=doc.to_dict()
    if p.get('version')!=version() or p.get('code')!=code or not valid_messages(p.get('messages')):return None
    # Never expose metadata beyond this public contract.
    return {'version':version(),'code':code,'name':str(p.get('name') or code)[:120],'messages':p['messages'],'machine_translated':True}

def list_packs(db):
    result=[]
    # Project-wide public metadata only. No paid Translation calls, no tenant data.
    for doc in db.collection(COLLECTION).document(version()).collection('packs').select(['code','name','version']).limit(500).stream():
        p=doc.to_dict()
        if p.get('version')==version() and valid_code(p.get('code')) and doc.id==p['code']:
            result.append({'code':p['code'],'name':str(p.get('name') or p['code'])[:120],'machine_translated':True})
    return sorted(result,key=lambda p:p['name'].casefold())

def discover(client,parent):
    response=client.get_supported_languages(request={'parent':parent,'display_language_code':'en'},timeout=30)
    return {l.language_code:l.display_name or l.language_code for l in response.languages
            if l.support_target and valid_code(l.language_code) and l.language_code!='en'}

def chunks(values,limit=4500):
    batch=[];size=0
    for v in values:
        if len(v)>limit:raise ValueError('Source message exceeds batch limit')
        if batch and (size+len(v)>limit or len(batch)>=100):
            yield batch;batch=[];size=0
        batch.append(v);size+=len(v)
    if batch:yield batch

def translate_pack(client,parent,code,name,glossary=None):
    if not valid_code(code) or code=='en':raise ValueError('Invalid target')
    messages={}
    for batch in chunks(source()):
        request={'parent':parent,'source_language_code':'en','target_language_code':code,'mime_type':'text/plain','contents':batch}
        if glossary:request['glossary_config']={'glossary':glossary}
        response=client.translate_text(request=request,timeout=60,retry=None)
        rows=response.glossary_translations if glossary else response.translations
        if len(rows)!=len(batch):raise ValueError('Translation count mismatch')
        messages.update(zip(batch,(row.translated_text for row in rows),strict=True))
    if not valid_messages(messages):raise ValueError('Invalid translated pack')
    return {'version':version(),'code':code,'name':name[:120],'messages':messages,'machine_translated':True}

# Short process cache avoids repeatedly reading public packs from Firestore.
# Only version-matched, validated public content is cached. No credentials or shop data.
_cache=OrderedDict()
_lock=Lock()
def cached_public(db,code=None):
    key=(id(db),version(),code)
    with _lock:
        now=monotonic()
        entry=_cache.get(key)
        if entry and entry[0]>now:
            _cache.move_to_end(key)
            return entry[1]
        value=list_packs(db) if code is None else read_pack(db,code)
        _cache[key]=(now+(120 if value is not None else 30),value)
        _cache.move_to_end(key)
        while len(_cache)>256:_cache.popitem(last=False)
        return value
