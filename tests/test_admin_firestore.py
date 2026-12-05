"""Admin API against an isolated Firestore emulator (real transactions, real AuthGuard).

Firebase Auth is not emulated, so `firebase_admin.auth` and Identity Toolkit stay faked.
All ids/emails are unique per test run; nothing is wiped (the emulator may be shared).
"""
import os, uuid
import pytest
if not os.getenv('FIRESTORE_EMULATOR_HOST'):
    pytest.skip('Firestore emulator not configured', allow_module_level=True)
import httpx
from fastapi.testclient import TestClient
from google.cloud import firestore
from app import main, admin
from app.auth_guard import AuthGuard
from app.core import Conflict
from app.firestore_store import FirestoreStore
from app.security import Security, COOKIE
from test_admin import FakeAuth, identity_toolkit, h, ORIGIN, ADMIN_COOKIE  # tests/ on sys.path


@pytest.fixture
def env(monkeypatch):
    db = firestore.Client(project='hisaab-test')
    auth = FakeAuth()
    run = uuid.uuid4().hex[:10]
    original_add = auth.add
    auth.add = lambda email, password, disabled=False: _unique(original_add(email, password, disabled), auth, run)
    sec = Security.__new__(Security)
    sec.mode, sec.production, sec.origin = 'production', True, 'https://hisaab.example'
    sec.auth, sec.db, sec.firebase, sec.guard = auth, db, None, AuthGuard(db)
    sec.text_limit, sec.live_limit = 100, 30
    monkeypatch.setenv('FIREBASE_WEB_API_KEY', 'test-web-key')
    monkeypatch.setattr(main, 'security', sec)
    monkeypatch.setattr(httpx, 'post', identity_toolkit(auth))
    monkeypatch.setattr(admin, 'SHOP_LIMIT', 100000)  # shared emulator: see every shop
    boss = auth.add(f'boss-{run}@example.com', 'admin-pass-1')
    db.collection('platform_admins').document(h(boss.uid)).set({'active': True, 'email': boss.email})
    return run, db, auth, boss, TestClient(main.app, base_url='https://hisaab.example')


def _unique(user, auth, run):
    # Re-key fake users with run-unique uids so membership docs never collide across runs.
    old = user.uid
    user.uid = f'{old}-{run}'
    auth.users[user.uid] = auth.users.pop(old)
    auth.passwords[user.uid] = auth.passwords.pop(old)
    return user


def test_emulator_admin_flow_create_overview_disable(env):
    run, db, auth, boss, client = env
    r = client.post('/api/admin/login', json={'email': boss.email, 'password': 'admin-pass-1'}, headers=ORIGIN)
    assert r.status_code == 200
    assert db.collection('admin_sessions').document(admin.digest(client.cookies.get(ADMIN_COOKIE))).get().exists

    email = f'owner-{run}@example.com'
    r = client.post('/api/admin/shops', json={'shop_name': f'Shop {run}', 'owner_email': email, 'owner_password': 'temp-pass-9'}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    entry = r.json()
    owner = auth.get_user_by_email(email)
    shop = db.collection('shops').document(entry['shop_id']).get().to_dict()
    assert shop['name'] == f'Shop {run}' and shop['created'] is not None  # server timestamp resolved
    assert db.collection('memberships').document(h(owner.uid)).get().to_dict() == {'shop_id': entry['shop_id'], 'role': 'owner', 'active': True}

    # Existing membership: rejected in the transaction, no second shop.
    r = client.post('/api/admin/shops', json={'shop_name': 'Dup', 'owner_email': email, 'owner_password': 'temp-pass-9'}, headers=ORIGIN)
    assert r.status_code == 409

    # Real per-shop totals document written by the shop store.
    store = FirestoreStore(db, entry['shop_id'], owner.uid)
    store.add_product(f'Rice {run}', 'g', 6000, 5000, 1000)
    store.add_customer(f'Buyer {run}', 100000)
    data = client.get('/api/admin/overview').json()
    mine = next(s for s in data['shops'] if s['shop_id'] == entry['shop_id'])
    assert (mine['products'], mine['customers'], mine['sales_total']) == (1, 1, 0)
    assert mine['created'] and mine['members'][0]['email'] == email
    assert data['totals']['users'] == 1  # only this run's fake users exist in Auth

    # The new owner signs in to their shop; disabling flips both flags and ends the session.
    shop_client = TestClient(main.app, base_url='https://hisaab.example')
    assert shop_client.post('/api/login', json={'email': email, 'password': 'temp-pass-9'}, headers=ORIGIN).status_code == 200
    assert shop_client.get('/api/session').json()['shop_id'] == entry['shop_id']
    assert client.post(f'/api/admin/users/{owner.uid}/disable', json={}, headers=ORIGIN).json()['active'] is False
    assert db.collection('memberships').document(h(owner.uid)).get().to_dict()['active'] is False
    assert auth.users[owner.uid].disabled is True
    assert shop_client.get('/api/session').status_code == 401
    assert client.post(f'/api/admin/users/{owner.uid}/enable', json={}, headers=ORIGIN).json()['active'] is True
    assert db.collection('memberships').document(h(owner.uid)).get().to_dict()['active'] is True

    # Logout revokes server-side (revoked_sessions + admin_sessions record removed).
    cookie = client.cookies.get(ADMIN_COOKIE)
    assert client.post('/api/admin/logout', json={}, headers=ORIGIN).status_code == 200
    assert not db.collection('admin_sessions').document(admin.digest(cookie)).get().exists
    client.cookies.set(ADMIN_COOKIE, cookie)
    assert client.get('/api/admin/session').status_code == 401


def test_emulator_shop_session_is_not_an_admin_session(env):
    run, db, auth, boss, client = env
    shop_id = str(uuid.uuid4())
    db.collection('shops').document(shop_id).set({'name': 'Own shop', 'created': firestore.SERVER_TIMESTAMP})
    db.collection('memberships').document(h(boss.uid)).set({'shop_id': shop_id, 'role': 'owner', 'active': True})
    assert client.post('/api/login', json={'email': boss.email, 'password': 'admin-pass-1'}, headers=ORIGIN).status_code == 200
    client.cookies.set(ADMIN_COOKIE, client.cookies.get(COOKIE))
    assert client.get('/api/admin/overview').status_code == 401


def test_emulator_create_shop_transaction_rejects_membership_race(env, monkeypatch):
    run, db, auth, boss, client = env
    user = auth.add(f'race-{run}@example.com', 'pw-123456')
    service = admin.AdminService(main.security)
    real = admin._run_transaction

    def racing(dbx, fn):
        # Another request creates the membership just before this transaction commits.
        db.collection('memberships').document(h(user.uid)).set({'shop_id': str(uuid.uuid4()), 'role': 'owner', 'active': True})
        return real(dbx, fn)
    monkeypatch.setattr(admin, '_run_transaction', racing)
    with pytest.raises(Conflict):
        service.create_shop(f'Race {run}', user.email, 'ignored-pass')
