import os, subprocess, sys, uuid
import pytest
from fastapi.testclient import TestClient
from app import main
from app.core import Store
from app.security import Principal, COOKIE

class FakeSecurity:
    production=True
    origin='https://hisaab.example'
    def __init__(self,tmp_path):
        self.shops={x:Store(tmp_path/(x+'.sqlite3')) for x in ('a','b')};self.revoked=set();self.role='owner'
    def origin_ok(self,origin): return origin==self.origin
    def authenticate(self,cookie):
        if cookie not in self.shops or cookie in self.revoked: raise PermissionError()
        return Principal(cookie,cookie,self.role)
    def revoke_session(self,cookie):
        self.authenticate(cookie);self.revoked.add(cookie)
    def store_for(self,p): return self.shops[p.shop_id]
    def login(self,email,password):
        if email=='a@example.com' and password=='correct': return 'a'
        raise PermissionError()

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(main,'security',FakeSecurity(tmp_path))
    return TestClient(main.app,base_url='https://hisaab.example')
ORIGIN={'Origin':'https://hisaab.example'}

def sign_in(client):
    r=client.post('/api/login',json={'email':'a@example.com','password':'correct'},headers=ORIGIN)
    assert r.status_code==200
    cookie=r.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'secure' in cookie and 'samesite=strict' in cookie

def test_auth_and_origin(client):
    assert client.get('/api/state').status_code==401
    assert client.post('/api/login',json={'email':'a@example.com','password':'correct'}).status_code==403
    sign_in(client)
    assert client.get('/api/state').status_code==200
    assert client.post('/api/customers',json={'name':'Test','credit_limit':0},headers={'Origin':'https://evil.example'}).status_code==403
    r=client.post('/api/customers',json={'name':'Test','credit_limit':0},headers=ORIGIN)
    assert r.status_code==200
    assert client.get('/api/state').headers['cache-control']=='no-store'
    assert client.post('/api/logout',json={},headers=ORIGIN).status_code==200
    assert client.get('/api/state').status_code==401

def test_tenant_boundary(client):
    sign_in(client)
    p=client.post('/api/products',json={'name':'Private A','unit':'unit','price':1200,'stock':8,'threshold':1},headers=ORIGIN).json()
    client.cookies.clear();client.cookies.set(COOKIE,'b')
    assert client.get('/api/state').json()['products']==[]
    req={'items':[{'product_id':p['id'],'quantity':1}]}
    assert client.post('/api/drafts',json=req,headers=ORIGIN).status_code==409

def test_password_not_echoed_and_size_limit(client):
    r=client.post('/api/login',json={'email':'a@example.com','password':'SECRET'*30},headers=ORIGIN)
    assert r.status_code==422 and 'SECRET' not in r.text
    assert client.post('/api/login',content=b'x'*65537,headers=ORIGIN).status_code==413

def test_cloud_run_fails_closed():
    env=dict(os.environ,K_SERVICE='hisaab',HISAAB_MODE='local')
    p=subprocess.run([sys.executable,'-c','from app.security import Security; Security()'],env=env,capture_output=True,text=True)
    assert p.returncode!=0 and 'Cloud Run requires production mode' in p.stderr

def test_websocket_requires_origin_and_session(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('/ws/live',headers={'Origin':'https://evil.example'}): pass
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('/ws/live',headers=ORIGIN): pass

def test_agent_routes_auth(client):
    for route in ['workflows','context','alerts','briefing']:
        assert client.get('/api/agent/'+route).status_code==401
    assert client.post('/api/agent/context/clear',json={},headers=ORIGIN).status_code==401
    sign_in(client)
    assert client.get('/api/agent/workflows').json()==[]
    assert client.get('/api/agent/context').json()=={}
    assert client.get('/api/agent/alerts').json()['near_credit_limit']==[]

def test_review_and_stream_require_session(client):
    assert client.post('/api/actions',json={'kind':'restock','entity_id':'x','amount':1},headers=ORIGIN).status_code==401
    assert client.post('/api/agent/command/stream',json={'text':'test'},headers=ORIGIN).status_code==401

def test_mobile_bearer_boundary(client):
    login=client.post('/api/mobile/login',json={'email':'a@example.com','password':'correct'})
    assert login.status_code==200 and 'set-cookie' not in login.headers
    token=login.json()['token']
    auth={'Authorization':'Bearer '+token}
    assert client.get('/api/session',headers=auth).json()['shop_id']=='a'
    assert client.post('/api/products',headers=auth,json={'name':'Native product','unit':'unit','price':100,'stock':3,'threshold':1}).status_code==200
    assert client.get('/api/state',headers={'Authorization':'Bearer b'}).json()['products']==[]
    assert client.post('/api/mobile/login',headers={'Origin':'https://evil.example'},json={'email':'a@example.com','password':'correct'}).status_code==403
    assert client.post('/api/customers',headers={**auth,'Origin':'https://evil.example'},json={'name':'Blocked','credit_limit':0}).status_code==403
    assert client.get('/api/state',headers={'Authorization':'Bearer invalid'}).status_code==401
    assert client.post('/api/mobile/voice',json={'data':'abc'}).status_code==403

def test_mobile_audio_boundary():
    import base64
    from app.core import Conflict
    from hisaab_agent.mobile_voice import decode_recording
    with pytest.raises(Conflict):decode_recording('invalid')
    with pytest.raises(Conflict):decode_recording(base64.b64encode(b'not a recording').decode())

def test_native_websocket_auth_boundary(client,monkeypatch):
    from starlette.websockets import WebSocketDisconnect
    monkeypatch.setattr(main.security,'live_limit',30,raising=False)
    monkeypatch.setattr(Store,'consume_ai_quota',lambda *a:None,raising=False)
    monkeypatch.delenv('GOOGLE_CLOUD_PROJECT',raising=False)
    with client.websocket_connect('/ws/live',headers={'Authorization':'Bearer a'}) as ws:
        assert ws.receive_json()['type']=='error'  # authenticated, cloud unavailable
    for headers in ({'Authorization':'Bearer a','Origin':'https://evil.example'},{'Authorization':'Bearer invalid'}):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect('/ws/live',headers=headers): pass


def test_diagnostics_owner_scope(client):
    assert client.get('/api/diagnostics').status_code==401
    sign_in(client)
    data=client.get('/api/diagnostics')
    assert data.status_code==200 and data.json()['scope']=='authenticated_shop'
def test_new_cloud_endpoints_are_authenticated(client,monkeypatch):
    monkeypatch.delenv('GOOGLE_CLOUD_PROJECT',raising=False)
    speech={'data':'abc','language':'auto'}
    spoken={'text':'Test','language':'en-IN'}
    token={'token':'test-token-12345678901234567890'}
    for path,body in [('agent/transcribe',speech),('agent/speak',spoken),('notifications/register',token),('notifications/unregister',token)]:
        assert client.post('/api/'+path,json=body,headers=ORIGIN).status_code==401
    sign_in(client)
    assert client.post('/api/agent/transcribe',json=speech,headers=ORIGIN).status_code==503
    assert client.post('/api/agent/speak',json=spoken,headers=ORIGIN).status_code==503
    assert client.post('/api/notifications/register',json=token,headers=ORIGIN).status_code==503

def test_logout_revokes_stolen_cookie_and_native_bearer(client):
    sign_in(client)
    assert client.post('/api/logout',json={},headers=ORIGIN).status_code==200
    assert client.get('/api/session',headers={'Authorization':'Bearer a'}).status_code==401

def test_operator_cannot_modify_catalogue_or_commit_movements(client):
    sign_in(client)
    main.security.role='operator'
    assert client.get('/api/state').status_code==200
    assert client.post('/api/products',headers=ORIGIN,json={'name':'Blocked','unit':'unit','price':100,'stock':1,'threshold':0}).status_code==403
    assert client.post('/api/customers',headers=ORIGIN,json={'name':'Blocked','credit_limit':0}).status_code==403
    assert client.post('/api/actions',headers=ORIGIN,json={'kind':'restock','entity_id':'x','amount':1}).status_code==403
    assert client.post('/api/actions/x/commit',headers=ORIGIN,json={'approved':True,'confirmation_token':'x'}).status_code==403
    assert client.post('/api/movements/restock',headers=ORIGIN,json={'entity_id':'x','amount':1,'request_id':'x','approved':True}).status_code==403
    assert client.get('/api/diagnostics').status_code==403

def test_login_limit_shared_boundary(client,monkeypatch):
    from app.auth_guard import LoginLimit
    def blocked(*a):raise LoginLimit()
    monkeypatch.setattr(main.security,'login',blocked)
    for path,headers in [('login',ORIGIN),('mobile/login',{})]:
        r=client.post('/api/'+path,json={'email':'a@example.com','password':'x'},headers=headers)
        assert r.status_code==429 and r.headers['Retry-After']=='300'

def test_local_demo_blocks_rebinding_and_cross_origin(monkeypatch,tmp_path):
    from app.security import Security
    monkeypatch.delenv('K_SERVICE',raising=False)
    monkeypatch.setenv('HISAAB_MODE','local')
    monkeypatch.setenv('HISAAB_LOCAL_ORIGIN','http://localhost:8080')
    monkeypatch.setattr(main,'security',Security())
    monkeypatch.setattr(main,'local_store',Store(tmp_path/'local-demo.sqlite3'))
    c=TestClient(main.app,base_url='http://localhost:8080')
    assert c.get('/healthz').status_code==200
    assert c.get('/api/state',headers={'Host':'evil.example'}).status_code==403
    body={'name':'Test','unit':'unit','price':100,'stock':1,'threshold':0}
    assert c.post('/api/products',json=body,headers={'Origin':'http://evil.example'}).status_code==403
    assert c.post('/api/products',json=body,headers={'Origin':'http://localhost:8080'}).status_code==200


def test_direct_local_startup_guards_http_and_websocket(monkeypatch,tmp_path):
    from starlette.websockets import WebSocketDisconnect
    from app.security import Security

    monkeypatch.setenv('HISAAB_MODE','local')
    monkeypatch.delenv('HISAAB_LOCAL_ORIGIN',raising=False)
    monkeypatch.delenv('GOOGLE_CLOUD_PROJECT',raising=False)
    monkeypatch.setattr(main,'security',Security())
    monkeypatch.setattr(main,'local_store',Store(tmp_path/'direct-local.sqlite3'))
    local=TestClient(main.app,base_url='http://127.0.0.1:8765')
    allowed={'Origin':'http://127.0.0.1:8765'}
    body={'name':'Test','unit':'unit','price':100,'stock':1,'threshold':0}
    assert local.get('/api/state',headers={'Host':'outside.example'}).status_code==403
    assert local.post('/api/products',json=body,headers={'Origin':'http://localhost:8765'}).status_code==403
    assert local.post('/api/products',json=body,headers={'Sec-Fetch-Site':'cross-site'}).status_code==403
    for invalid in ({'Host':'outside.example',**allowed},{'Origin':'http://localhost:8765'}):
        with pytest.raises(WebSocketDisconnect):
            with local.websocket_connect('ws://127.0.0.1:8765/ws/live',headers=invalid):
                pass
    with local.websocket_connect('ws://127.0.0.1:8765/ws/live',headers=allowed) as ws:
        assert ws.receive_json()['type']=='error'  # Origin accepted, cloud unconfigured.
    assert local.get('/api/state').json()['products']==[]
    assert local.post('/api/products',json=body,headers=allowed).status_code==200
