"""Platform admin API against in-memory Firebase Auth and Firestore fakes.

No network, no emulator: the real Security/admin code paths run with fake
`auth`, `db`, AuthGuard and Identity Toolkit (httpx.post) objects.
"""
import datetime as dt, hashlib, itertools, json, uuid
from types import SimpleNamespace
import httpx
import pytest
from fastapi.testclient import TestClient
from google.api_core.exceptions import AlreadyExists, NotFound
from app import main, admin, observability
from app.auth_guard import LoginLimit
from app.core import Store
from app.security import Security, COOKIE

ORIGIN = {'Origin': 'https://hisaab.example'}
ADMIN_COOKIE = '__Host-hisaab-admin'


def h(uid):
    return hashlib.sha256(uid.encode()).hexdigest()


# ---- Firestore fake -------------------------------------------------------
class Snap:
    def __init__(self, ref, data):
        self.reference, self.id, self._data = ref, ref.id, data
        self.exists = data is not None

    def to_dict(self):
        return dict(self._data) if self._data is not None else None


class Ref:
    def __init__(self, db, path):
        self.db, self.path, self.id = db, path, path.rsplit('/', 1)[-1]

    def collection(self, name):
        return Col(self.db, self.path + '/' + name)

    def get(self, transaction=None, timeout=None):
        self.db.reads.append(self.path)
        return Snap(self, self.db.docs.get(self.path))

    def set(self, data, merge=False):
        old = self.db.docs.get(self.path) or {}
        self.db.docs[self.path] = {**old, **data} if merge else dict(data)

    def create(self, data):
        if self.path in self.db.docs:
            raise AlreadyExists(self.path)
        self.db.docs[self.path] = dict(data)

    def update(self, data):
        if self.path not in self.db.docs:
            raise NotFound(self.path)
        self.db.docs[self.path].update(data)

    def delete(self):
        self.db.docs.pop(self.path, None)


class Col:
    def __init__(self, db, path, n=None):
        self.db, self.path, self.n = db, path, n

    def document(self, doc_id):
        return Ref(self.db, self.path + '/' + doc_id)

    def limit(self, n):
        return Col(self.db, self.path, n)

    def stream(self, timeout=None):
        self.db.streamed.append(self.path)
        depth = self.path.count('/') + 1
        paths = sorted(p for p in self.db.docs if p.startswith(self.path + '/') and p.count('/') == depth)
        return [Snap(Ref(self.db, p), self.db.docs[p]) for p in paths[:self.n]]


class Tx:
    def __init__(self):
        self.ops = []

    def create(self, ref, data):
        self.ops.append(lambda: ref.create(data))

    def set(self, ref, data, merge=False):
        self.ops.append(lambda: ref.set(data, merge=merge))

    def update(self, ref, data):
        self.ops.append(lambda: ref.update(data))

    def delete(self, ref):
        self.ops.append(ref.delete)


class FakeDB:
    def __init__(self):
        self.docs, self.streamed, self.reads = {}, [], []

    def collection(self, name):
        return Col(self, name)

    def get_all(self, refs, timeout=None):
        # Firestore does not guarantee order; return reversed to prove callers do not rely on it.
        return [Snap(r, self.docs.get(r.path)) for r in reversed(list(refs))]


def fake_transaction(db, fn):
    tx = Tx()
    result = fn(tx)
    for op in tx.ops:
        op()
    return result


# ---- Firebase Auth fake ---------------------------------------------------
class UserNotFoundError(Exception):
    pass


class EmailAlreadyExistsError(Exception):
    pass


class FakeAuth:
    UserNotFoundError = UserNotFoundError
    EmailAlreadyExistsError = EmailAlreadyExistsError

    def __init__(self):
        self.users, self.passwords, self.revoked_at, self.sessions = {}, {}, {}, {}
        self.clock, self.ids = itertools.count(1), itertools.count(1)

    def add(self, email, password, disabled=False):
        uid = f'uid{next(self.ids)}x'
        self.users[uid] = SimpleNamespace(uid=uid, email=email, disabled=disabled)
        self.passwords[uid] = password
        return self.users[uid]

    def get_user_by_email(self, email, app=None):
        for u in self.users.values():
            if u.email == email:
                return u
        raise UserNotFoundError(email)

    def get_user(self, uid, app=None):
        if uid not in self.users:
            raise UserNotFoundError(uid)
        return self.users[uid]

    def create_user(self, *, email, password, app=None, **kw):
        try:
            self.get_user_by_email(email)
        except UserNotFoundError:
            return self.add(email, password, disabled=kw.get('disabled', False))
        raise EmailAlreadyExistsError(email)

    def delete_user(self, uid, app=None):
        self.users.pop(uid)
        self.passwords.pop(uid)

    def update_user(self, uid, *, disabled=None, password=None, app=None):
        user = self.get_user(uid)
        if disabled is not None:
            user.disabled = bool(disabled)
        if password is not None:
            self.passwords[uid] = password
        return user

    def revoke_refresh_tokens(self, uid, app=None):
        self.revoked_at[uid] = next(self.clock)

    def list_users(self, page_token=None, max_results=1000, app=None):
        return SimpleNamespace(users=list(self.users.values())[:max_results], has_next_page=False)

    def verify_id_token(self, token, check_revoked=False, app=None):
        uid = token.removeprefix('id:')
        if uid not in self.users or self.users[uid].disabled:
            raise ValueError('invalid')
        return {'uid': uid}

    def create_session_cookie(self, token, expires_in, app=None):
        uid = self.verify_id_token(token)['uid']
        cookie = f'session-{next(self.clock)}-{uid}'
        self.sessions[cookie] = (uid, next(self.clock), expires_in)
        return cookie

    def verify_session_cookie(self, cookie, check_revoked=False, app=None):
        if cookie not in self.sessions:
            raise ValueError('invalid')
        uid, issued, _ = self.sessions[cookie]
        if check_revoked and (self.users[uid].disabled or self.revoked_at.get(uid, -1) >= issued):
            raise ValueError('revoked')
        return {'uid': uid}


class FakeGuard:
    def __init__(self):
        self.consumed, self.revoked_tokens, self.block = [], set(), False

    def consume(self, email):
        self.consumed.append(email)
        if self.block:
            raise LoginLimit()

    def revoked(self, token):
        return token in self.revoked_tokens

    def revoke(self, token):
        self.revoked_tokens.add(token)


def identity_toolkit(auth):
    def post(url, params=None, json=None, timeout=None):
        assert url.endswith('accounts:signInWithPassword') and params == {'key': 'test-web-key'}
        try:
            user = auth.get_user_by_email(json['email'])
        except UserNotFoundError:
            return SimpleNamespace(status_code=400, json=lambda: {})
        if auth.passwords[user.uid] != json['password'] or user.disabled:
            return SimpleNamespace(status_code=400, json=lambda: {})
        return SimpleNamespace(status_code=200, json=lambda: {'idToken': 'id:' + user.uid})
    return post


@pytest.fixture
def env(monkeypatch):
    auth, db = FakeAuth(), FakeDB()
    sec = Security.__new__(Security)
    sec.mode, sec.production, sec.origin = 'production', True, 'https://hisaab.example'
    sec.auth, sec.db, sec.firebase, sec.guard = auth, db, None, FakeGuard()
    sec.text_limit, sec.live_limit = 100, 30
    monkeypatch.setenv('FIREBASE_WEB_API_KEY', 'test-web-key')
    monkeypatch.setattr(main, 'security', sec)
    monkeypatch.setattr(admin, '_run_transaction', fake_transaction)
    monkeypatch.setattr(httpx, 'post', identity_toolkit(auth))
    audit = []
    monkeypatch.setattr(admin, 'emit', lambda event, **kw: audit.append((event, kw)))

    boss = auth.add('boss@example.com', 'admin-pass-1')
    db.collection('platform_admins').document(h(boss.uid)).set({'active': True, 'email': boss.email})
    owner = auth.add('owner@example.com', 'owner-pass-1')
    shop_id = str(uuid.uuid4())
    shop = db.collection('shops').document(shop_id)
    shop.set({'name': 'Ravi Stores', 'created': dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)})
    shop.collection('meta').document('totals').set({'product_count': 3, 'customer_count': 2, 'total_sales': 12345, 'sale_count': 4})
    shop.collection('products').document('p1').set({'name': 'Rice'})
    db.collection('memberships').document(h(owner.uid)).set({'shop_id': shop_id, 'role': 'owner', 'active': True})
    client = TestClient(main.app, base_url='https://hisaab.example')
    return SimpleNamespace(auth=auth, db=db, sec=sec, boss=boss, owner=owner, shop_id=shop_id, client=client, audit=audit)


def admin_login(env, email='boss@example.com', password='admin-pass-1'):
    return env.client.post('/api/admin/login', json={'email': email, 'password': password}, headers=ORIGIN)


def shop_login(env, email='owner@example.com', password='owner-pass-1'):
    return env.client.post('/api/login', json={'email': email, 'password': password}, headers=ORIGIN)


# ---- Admin session --------------------------------------------------------
def test_admin_login_requires_active_admin_record(env):
    r = admin_login(env, 'owner@example.com', 'owner-pass-1')
    assert r.status_code == 401 and 'set-cookie' not in r.headers
    assert admin_login(env, password='wrong-password').status_code == 401
    assert env.client.get('/api/admin/session').status_code == 401

    r = admin_login(env)
    assert r.status_code == 200 and r.json() == {'email': 'boss@example.com'}
    cookie = r.headers['set-cookie']
    assert cookie.startswith(ADMIN_COOKIE + '=')
    lowered = cookie.lower()
    for flag in ('httponly', 'secure', 'samesite=strict', 'path=/'):
        assert flag in lowered
    assert COOKIE + '=' not in cookie.replace(ADMIN_COOKIE + '=', '')
    assert env.client.get('/api/admin/session').json() == {'email': 'boss@example.com'}
    assert env.sec.guard.consumed == ['owner@example.com', 'boss@example.com', 'boss@example.com']

    # A deactivated admin record stops existing sessions on the next request.
    env.db.collection('platform_admins').document(h(env.boss.uid)).set({'active': False, 'email': 'boss@example.com'})
    assert env.client.get('/api/admin/session').status_code == 401
    env.client.cookies.clear()
    assert admin_login(env).status_code == 401


def test_admin_login_rate_limit_origin_and_no_password_echo(env):
    assert env.client.post('/api/admin/login', json={'email': 'boss@example.com', 'password': 'admin-pass-1'}).status_code == 403
    r = env.client.post('/api/admin/login', json={'email': 'boss@example.com', 'password': 'SECRET' * 30}, headers=ORIGIN)
    assert r.status_code == 422 and 'SECRET' not in r.text
    env.sec.guard.block = True
    r = admin_login(env)
    assert r.status_code == 429 and r.headers['Retry-After'] == '300'


def test_shop_users_cannot_call_admin_endpoints(env):
    r = shop_login(env)
    assert r.status_code == 200
    shop_cookie = env.client.cookies.get(COOKIE)
    assert env.client.get('/api/session').json()['shop_id'] == env.shop_id
    body = {'shop_name': 'X', 'owner_email': 'x@example.com', 'owner_password': 'temporary-1'}
    assert env.client.get('/api/admin/overview').status_code == 401
    assert env.client.get('/api/admin/session').status_code == 401
    assert env.client.post('/api/admin/shops', json=body, headers=ORIGIN).status_code == 401
    assert env.client.post(f'/api/admin/users/{env.owner.uid}/disable', json={}, headers=ORIGIN).status_code == 401
    # Replaying the shop session under the admin cookie name is still not an admin session.
    env.client.cookies.set(ADMIN_COOKIE, shop_cookie)
    assert env.client.get('/api/admin/overview').status_code == 401
    assert env.client.post(f'/api/admin/users/{env.owner.uid}/disable', json={}, headers=ORIGIN).status_code == 401
    assert env.auth.users[env.owner.uid].disabled is False


def test_admin_and_shop_cookies_never_mix(env):
    assert admin_login(env).status_code == 200
    admin_cookie = env.client.cookies.get(ADMIN_COOKIE)
    assert env.client.cookies.get(COOKIE) is None
    assert env.client.get('/api/session').status_code == 401  # admin session is not a shop session
    env.client.cookies.set(COOKIE, admin_cookie)
    assert env.client.get('/api/session').status_code == 401  # admin has no shop membership
    env.client.cookies.clear()

    # Even an admin who also owns a shop cannot promote their shop session to admin.
    env.db.collection('memberships').document(h(env.boss.uid)).set({'shop_id': env.shop_id, 'role': 'owner', 'active': True})
    assert shop_login(env, 'boss@example.com', 'admin-pass-1').status_code == 200
    boss_shop_cookie = env.client.cookies.get(COOKIE)
    env.client.cookies.set(ADMIN_COOKIE, boss_shop_cookie)
    assert env.client.get('/api/admin/session').status_code == 401

    # Admin logout revokes the presented admin session server-side.
    env.client.cookies.clear()
    env.client.cookies.set(ADMIN_COOKIE, admin_cookie)
    assert env.client.get('/api/admin/session').status_code == 200
    r = env.client.post('/api/admin/logout', json={}, headers=ORIGIN)
    assert r.status_code == 200 and ADMIN_COOKIE in r.headers['set-cookie']
    env.client.cookies.set(ADMIN_COOKIE, admin_cookie)
    assert env.client.get('/api/admin/session').status_code == 401
    assert env.client.get('/api/admin/overview').status_code == 401


# ---- Overview -------------------------------------------------------------
def test_overview_reads_totals_documents_not_collections(env):
    empty = str(uuid.uuid4())
    env.db.collection('shops').document(empty).set({'name': 'Empty Shop'})
    assert admin_login(env).status_code == 200
    env.db.streamed.clear()
    data = env.client.get('/api/admin/overview').json()
    assert env.db.streamed == ['shops']  # no per-shop collection scans
    by_id = {s['shop_id']: s for s in data['shops']}
    assert by_id[env.shop_id] == {
        'shop_id': env.shop_id, 'name': 'Ravi Stores', 'created': '2026-12-01T00:00:00+00:00',
        'members': [{'uid': env.owner.uid, 'email': 'owner@example.com', 'role': 'owner', 'active': True, 'disabled': False}],
        'products': 3, 'customers': 2, 'sales_total': 12345,
    }
    assert by_id[empty] == {'shop_id': empty, 'name': 'Empty Shop', 'created': None, 'members': [],
                            'products': 0, 'customers': 0, 'sales_total': 0}
    assert data['totals'] == {'shops': 2, 'users': 1, 'sales_total': 12345}


def test_overview_caps_shops(env, monkeypatch):
    for _ in range(3):
        env.db.collection('shops').document(str(uuid.uuid4())).set({'name': 'More'})
    monkeypatch.setattr(admin, 'SHOP_LIMIT', 2)
    assert admin_login(env).status_code == 200
    assert len(env.client.get('/api/admin/overview').json()['shops']) == 2


# ---- Create shop ----------------------------------------------------------
def test_create_shop_creates_user_shop_and_membership(env):
    assert admin_login(env).status_code == 200
    body = {'shop_name': '  New Mart ', 'owner_email': 'New@Example.com', 'owner_password': 'temp-pass-9'}
    r = env.client.post('/api/admin/shops', json=body, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert 'temp-pass-9' not in r.text
    entry = r.json()
    user = env.auth.get_user_by_email('new@example.com')
    assert env.auth.passwords[user.uid] == 'temp-pass-9'
    assert entry['name'] == 'New Mart' and entry['account_created'] is True
    assert entry['members'] == [{'uid': user.uid, 'email': 'new@example.com', 'role': 'owner', 'active': True, 'disabled': False}]
    assert (entry['products'], entry['customers'], entry['sales_total']) == (0, 0, 0)
    shop = env.db.docs['shops/' + entry['shop_id']]
    assert shop['name'] == 'New Mart' and 'created' in shop
    assert env.db.docs['memberships/' + h(user.uid)] == {'shop_id': entry['shop_id'], 'role': 'owner', 'active': True}
    assert ('admin', {'operation': 'create_shop', 'actor': env.boss.uid, 'subject': user.uid}) in env.audit

    # The new owner can sign in to their own (empty) shop.
    env.client.cookies.clear()
    assert shop_login(env, 'new@example.com', 'temp-pass-9').status_code == 200
    assert env.client.get('/api/session').json()['shop_id'] == entry['shop_id']


def test_create_shop_rejects_existing_membership_and_attaches_free_account(env):
    assert admin_login(env).status_code == 200
    before = set(env.db.docs)
    r = env.client.post('/api/admin/shops', json={'shop_name': 'Dup', 'owner_email': 'owner@example.com', 'owner_password': 'temp-pass-9'}, headers=ORIGIN)
    assert r.status_code == 409 and 'temp-pass-9' not in r.text
    assert set(env.db.docs) == before
    assert env.auth.passwords[env.owner.uid] == 'owner-pass-1'

    free = env.auth.add('free@example.com', 'own-password-1')
    r = env.client.post('/api/admin/shops', json={'shop_name': 'Free Mart', 'owner_email': 'free@example.com', 'owner_password': 'ignored-pass'}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()['account_created'] is False
    assert env.auth.passwords[free.uid] == 'own-password-1'  # existing password untouched
    assert env.db.docs['memberships/' + h(free.uid)]['shop_id'] == r.json()['shop_id']


def test_create_shop_rolls_back_new_user_when_write_fails(env, monkeypatch):
    assert admin_login(env).status_code == 200

    def failing(db, fn):
        raise RuntimeError('commit failed')
    monkeypatch.setattr(admin, '_run_transaction', failing)
    users = set(env.auth.users)
    r = env.client.post('/api/admin/shops', json={'shop_name': 'Fail', 'owner_email': 'fail@example.com', 'owner_password': 'temp-pass-9'}, headers=ORIGIN)
    assert r.status_code == 503 and 'temp-pass-9' not in r.text
    assert set(env.auth.users) == users


@pytest.mark.parametrize('body', [
    {'shop_name': 'Ok', 'owner_email': 'a@example.com', 'owner_password': 'Qz7%k'},
    {'shop_name': 'Ok', 'owner_email': 'a@example.com', 'owner_password': 'x' * 129},
    {'shop_name': '', 'owner_email': 'a@example.com', 'owner_password': 'long-enough'},
    {'shop_name': '   ', 'owner_email': 'a@example.com', 'owner_password': 'long-enough'},
    {'shop_name': 'x' * 81, 'owner_email': 'a@example.com', 'owner_password': 'long-enough'},
    {'shop_name': 'Ok', 'owner_email': 'not-an-email', 'owner_password': 'long-enough'},
    {'shop_name': 'Ok', 'owner_email': 'a@example.com', 'owner_password': 'long-enough', 'shop_id': 'x'},
])
def test_create_shop_validation(env, body):
    assert admin_login(env).status_code == 200
    r = env.client.post('/api/admin/shops', json=body, headers=ORIGIN)
    assert r.status_code == 422
    assert body['owner_password'] not in r.text


# ---- Disable / enable -----------------------------------------------------
def test_disable_and_enable_flip_both_flags(env):
    assert shop_login(env).status_code == 200
    owner_cookie = env.client.cookies.get(COOKIE)
    env.client.cookies.clear()
    assert admin_login(env).status_code == 200
    r = env.client.post(f'/api/admin/users/{env.owner.uid}/disable', json={}, headers=ORIGIN)
    assert r.status_code == 200
    assert r.json() == {'uid': env.owner.uid, 'email': 'owner@example.com', 'role': 'owner', 'active': False, 'disabled': True}
    assert env.auth.users[env.owner.uid].disabled is True
    assert env.db.docs['memberships/' + h(env.owner.uid)]['active'] is False
    assert env.owner.uid in env.auth.revoked_at
    # The owner's existing shop session stops working.
    shop = TestClient(main.app, base_url='https://hisaab.example')
    shop.cookies.set(COOKIE, owner_cookie)
    assert shop.get('/api/session').status_code == 401

    r = env.client.post(f'/api/admin/users/{env.owner.uid}/enable', json={}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()['active'] is True and r.json()['disabled'] is False
    assert env.db.docs['memberships/' + h(env.owner.uid)]['active'] is True
    assert env.auth.users[env.owner.uid].disabled is False
    ops = [kw['operation'] for event, kw in env.audit if event == 'admin']
    assert ops[-2:] == ['disable_user', 'enable_user']
    assert 'owner@example.com' not in json.dumps(env.audit)
    assert shop_login(env).status_code == 200


def test_admin_cannot_disable_self_and_unknown_users_404(env):
    env.db.collection('memberships').document(h(env.boss.uid)).set({'shop_id': env.shop_id, 'role': 'owner', 'active': True})
    assert admin_login(env).status_code == 200
    r = env.client.post(f'/api/admin/users/{env.boss.uid}/disable', json={}, headers=ORIGIN)
    assert r.status_code == 400
    assert env.auth.users[env.boss.uid].disabled is False
    assert env.client.post('/api/admin/users/nobody/disable', json={}, headers=ORIGIN).status_code == 404
    loner = env.auth.add('loner@example.com', 'password-1')
    assert env.client.post(f'/api/admin/users/{loner.uid}/disable', json={}, headers=ORIGIN).status_code == 404
    assert env.client.post(f'/api/admin/users/{env.owner.uid}/disable', json={}, headers={'Origin': 'https://evil.example'}).status_code == 403


# ---- Reset password -------------------------------------------------------
NEW_PASSWORD = 'fresh-Pass-4821'


def test_reset_password_sets_password_ends_sessions_and_audits(env, caplog):
    assert shop_login(env).status_code == 200
    owner_cookie = env.client.cookies.get(COOKIE)
    env.client.cookies.clear()
    assert admin_login(env).status_code == 200
    with caplog.at_level('DEBUG'):
        r = env.client.post(f'/api/admin/users/{env.owner.uid}/password', json={'password': NEW_PASSWORD}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    assert r.json() == {'uid': env.owner.uid, 'email': 'owner@example.com', 'role': 'owner', 'active': True, 'disabled': False}
    assert NEW_PASSWORD not in r.text
    assert env.auth.passwords[env.owner.uid] == NEW_PASSWORD
    assert env.owner.uid in env.auth.revoked_at
    # The owner's existing shop session ends; only the new password signs in.
    shop = TestClient(main.app, base_url='https://hisaab.example')
    shop.cookies.set(COOKIE, owner_cookie)
    assert shop.get('/api/session').status_code == 401
    assert ('admin', {'operation': 'reset_password', 'actor': env.boss.uid, 'subject': env.owner.uid}) in env.audit
    assert NEW_PASSWORD not in json.dumps(env.audit) and 'owner@example.com' not in json.dumps(env.audit)
    assert NEW_PASSWORD not in caplog.text
    env.client.cookies.clear()
    assert shop_login(env).status_code == 401
    assert shop_login(env, password=NEW_PASSWORD).status_code == 200


@pytest.mark.parametrize('body', [{'password': 'Qz7%k-1'}, {'password': 'x' * 129}, {},
                                  {'password': NEW_PASSWORD, 'uid': 'other'}, {'password': 12345678}])
def test_reset_password_validation_never_echoes(env, body):
    assert admin_login(env).status_code == 200
    r = env.client.post(f'/api/admin/users/{env.owner.uid}/password', json=body, headers=ORIGIN)
    assert r.status_code == 422
    if isinstance(body.get('password'), str):
        assert body['password'] not in r.text
    assert env.auth.passwords[env.owner.uid] == 'owner-pass-1'
    assert env.owner.uid not in env.auth.revoked_at


def test_reset_password_guards(env):
    path = f'/api/admin/users/{env.owner.uid}/password'
    body = {'password': NEW_PASSWORD}
    # Shop sessions and other origins cannot reach it.
    assert shop_login(env).status_code == 200
    assert env.client.post(path, json=body, headers=ORIGIN).status_code == 401
    env.client.cookies.clear()
    assert admin_login(env).status_code == 200
    assert env.client.post(path, json=body, headers={'Origin': 'https://evil.example'}).status_code == 403
    assert env.client.post('/api/admin/users/nobody/password', json=body, headers=ORIGIN).status_code == 404
    loner = env.auth.add('loner@example.com', 'password-1')
    assert env.client.post(f'/api/admin/users/{loner.uid}/password', json=body, headers=ORIGIN).status_code == 404
    # Platform admins (another admin, or yourself) are not reset from the panel.
    other = env.auth.add('other-admin@example.com', 'other-admin-1')
    env.db.collection('platform_admins').document(h(other.uid)).set({'active': True, 'email': other.email})
    env.db.collection('memberships').document(h(other.uid)).set({'shop_id': env.shop_id, 'role': 'owner', 'active': True})
    env.db.collection('memberships').document(h(env.boss.uid)).set({'shop_id': env.shop_id, 'role': 'owner', 'active': True})
    for target in (other, env.boss):
        r = env.client.post(f'/api/admin/users/{target.uid}/password', json=body, headers=ORIGIN)
        assert r.status_code == 403 and NEW_PASSWORD not in r.text
        assert target.uid not in env.auth.revoked_at
    assert env.auth.passwords[other.uid] == 'other-admin-1' and env.auth.passwords[env.boss.uid] == 'admin-pass-1'
    assert ('admin', {'operation': 'reset_password', 'actor': env.boss.uid, 'subject': other.uid, 'status': 'rejected'}) in env.audit
    assert env.auth.passwords[env.owner.uid] == 'owner-pass-1'


def test_reset_password_service_failure_is_503_without_password(env, monkeypatch):
    assert admin_login(env).status_code == 200

    def failing(uid, **kw):
        raise RuntimeError('auth backend down ' + str(kw.get('password')))
    monkeypatch.setattr(env.auth, 'update_user', failing)
    r = env.client.post(f'/api/admin/users/{env.owner.uid}/password', json={'password': NEW_PASSWORD}, headers=ORIGIN)
    assert r.status_code == 503 and NEW_PASSWORD not in r.text
    assert env.owner.uid not in env.auth.revoked_at
    assert ('admin', {'operation': 'reset_password', 'actor': env.boss.uid, 'subject': env.owner.uid, 'status': 'error'}) in env.audit
    assert NEW_PASSWORD not in json.dumps(env.audit)


def test_admin_audit_event_is_privacy_safe(monkeypatch):
    entries = []
    monkeypatch.setattr(observability.LOG, 'info', lambda s: entries.append(json.loads(s)))
    observability.emit('admin', operation='disable_user', actor='uidA', subject='uidB', email='x@example.com', password='SECRET')
    assert entries[0]['event'] == 'admin' and entries[0]['actor'] == 'uidA' and entries[0]['subject'] == 'uidB'
    assert 'x@example.com' not in str(entries) and 'SECRET' not in str(entries)


# ---- Local mode -----------------------------------------------------------
def test_local_mode_admin_routes_404(monkeypatch, tmp_path):
    monkeypatch.delenv('K_SERVICE', raising=False)
    monkeypatch.setenv('HISAAB_MODE', 'local')
    monkeypatch.delenv('HISAAB_LOCAL_ORIGIN', raising=False)
    monkeypatch.setattr(main, 'security', Security())
    monkeypatch.setattr(main, 'local_store', Store(tmp_path / 'local.sqlite3'))
    c = TestClient(main.app, base_url='http://127.0.0.1:8765')
    origin = {'Origin': 'http://127.0.0.1:8765'}
    assert c.get('/api/admin/session').status_code == 404
    assert c.get('/api/admin/overview').status_code == 404
    assert c.post('/api/admin/login', json={'email': 'a@example.com', 'password': 'x'}, headers=origin).status_code == 404
    assert c.post('/api/admin/logout', json={}, headers=origin).status_code == 404
    assert c.post('/api/admin/shops', json={'shop_name': 'A', 'owner_email': 'a@example.com', 'owner_password': 'long-enough'}, headers=origin).status_code == 404
    assert c.post('/api/admin/users/abc/disable', json={}, headers=origin).status_code == 404
    assert c.post('/api/admin/users/abc/password', json={'password': 'long-enough'}, headers=origin).status_code == 404
    assert c.get('/api/config').json()['authentication_required'] is False
