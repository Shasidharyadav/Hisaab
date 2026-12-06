"""Platform administration API (production only).

Admins are Firebase users with an active `platform_admins/{sha256(uid)}` record.
They use a separate session cookie (ADMIN_COOKIE) that is only valid together with
a server-side `admin_sessions/{sha256(cookie)}` record created at admin sign-in, so a
shop session can never be replayed as an admin session. Every admin request
re-verifies the Firebase session cookie (with revocation check) and the admin record.
Passwords are never stored, logged or echoed. In local mode every route returns 404.
"""
import datetime as dt, hashlib, os, re, uuid
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.auth_guard import LoginLimit
from app.observability import emit

ADMIN_COOKIE = '__Host-hisaab-admin'
ADMIN_SESSION_SECONDS = 2 * 3600
SHOP_LIMIT = 200
USER_LIMIT = 1000
_EMAIL = re.compile(r'^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$')
_CONTROL = re.compile(r'[\x00-\x1f\x7f]')
Uid = Annotated[str, Path(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9._:-]+$')]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _security():
    from app import main  # resolved per request so tests and startup share one Security
    return main.security


def _production_only():
    if not _security().production:
        raise HTTPException(404, 'Not Found')


router = APIRouter(prefix='/api/admin', dependencies=[Depends(_production_only)])


def _run_transaction(db, fn):
    from google.cloud import firestore
    return firestore.transactional(fn)(db.transaction())


def _server_timestamp():
    from google.cloud import firestore
    return firestore.SERVER_TIMESTAMP


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class AdminLogin(Input):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class CreateShop(Input):
    shop_name: str = Field(min_length=1, max_length=80)
    owner_email: str = Field(min_length=3, max_length=254)
    owner_password: str = Field(min_length=8, max_length=128)

    @field_validator('shop_name')
    @classmethod
    def clean_name(cls, v):
        v = ' '.join(v.split())
        if not v or _CONTROL.search(v):
            raise ValueError('Enter a shop name')
        return v

    @field_validator('owner_email')
    @classmethod
    def clean_email(cls, v):
        v = v.strip().lower()
        if not _EMAIL.fullmatch(v):
            raise ValueError('Enter a valid email')
        return v


class ResetPassword(Input):
    password: str = Field(min_length=8, max_length=128)


class AdminService:
    """Firebase Auth + Firestore operations behind the admin routes."""

    def __init__(self, security):
        self.auth, self.db, self.app, self.guard = security.auth, security.db, security.firebase, security.guard

    # -- identity -----------------------------------------------------------
    def _admin_record(self, uid):
        snap = self.db.collection('platform_admins').document(digest(uid)).get()
        record = snap.to_dict() if snap.exists else None
        if not record or record.get('active') is not True:
            raise PermissionError('Not an admin')
        return record

    def _session_ref(self, cookie):
        return self.db.collection('admin_sessions').document(digest(cookie))

    def login(self, email, password):
        import httpx
        self.guard.consume(email)
        try:
            response = httpx.post('https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword',
                                  params={'key': os.environ['FIREBASE_WEB_API_KEY']},
                                  json={'email': email, 'password': password, 'returnSecureToken': True}, timeout=12)
            if response.status_code != 200:
                raise PermissionError('Sign-in failed')
            token = response.json()['idToken']
            uid = self.auth.verify_id_token(token, check_revoked=True, app=self.app)['uid']
            record = self._admin_record(uid)
            cookie = self.auth.create_session_cookie(token, expires_in=dt.timedelta(seconds=ADMIN_SESSION_SECONDS), app=self.app)
            # TTL on delete_at; the record binds this cookie to the admin surface only.
            self._session_ref(cookie).set({'delete_at': dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=ADMIN_SESSION_SECONDS + 3600)})
            return uid, cookie, record.get('email') or email
        except PermissionError:
            raise
        except Exception as e:
            raise PermissionError('Sign-in failed') from e

    def authenticate(self, cookie):
        if not isinstance(cookie, str) or not cookie or len(cookie) > 8192:
            raise PermissionError('Sign in required')
        try:
            uid = self.auth.verify_session_cookie(cookie, check_revoked=True, app=self.app)['uid']
        except Exception as e:
            raise PermissionError('Session invalid or expired') from e
        if self.guard.revoked(cookie) or not self._session_ref(cookie).get().exists:
            raise PermissionError('Session invalid or expired')
        record = self._admin_record(uid)
        return uid, record.get('email') or ''

    def logout(self, cookie):
        uid, _ = self.authenticate(cookie)
        self.guard.revoke(cookie)
        self._session_ref(cookie).delete()
        return uid

    # -- reads --------------------------------------------------------------
    @staticmethod
    def _member(user, membership):
        return {'uid': user.uid, 'email': user.email or '', 'role': membership.get('role'),
                'active': membership.get('active') is True, 'disabled': bool(user.disabled)}

    @staticmethod
    def _created(value):
        return value.isoformat() if hasattr(value, 'isoformat') else None

    def overview(self):
        shops = list(self.db.collection('shops').limit(SHOP_LIMIT).stream(timeout=8))
        totals_refs = [s.reference.collection('meta').document('totals') for s in shops]
        totals = {snap.reference.path: snap.to_dict() for snap in self.db.get_all(totals_refs, timeout=8) if snap.exists} if shops else {}
        # Membership documents are keyed by sha256(uid); map them back through the user list.
        users = list(self.auth.list_users(max_results=USER_LIMIT, app=self.app).users)
        by_hash = {digest(u.uid): u for u in users}
        member_refs = [self.db.collection('memberships').document(k) for k in by_hash]
        members = {}
        users_with_shop = 0
        for snap in (self.db.get_all(member_refs, timeout=8) if member_refs else []):
            m = snap.to_dict() if snap.exists else None
            if not m or not m.get('shop_id'):
                continue
            users_with_shop += 1
            members.setdefault(m['shop_id'], []).append(self._member(by_hash[snap.id], m))
        entries = []
        for s, ref in zip(shops, totals_refs):
            data, t = s.to_dict() or {}, totals.get(ref.path) or {}
            entries.append({'shop_id': s.id, 'name': data.get('name') or 'Unnamed shop', 'created': self._created(data.get('created')),
                            'members': sorted(members.get(s.id, []), key=lambda m: m['email']),
                            'products': int(t.get('product_count', 0)), 'customers': int(t.get('customer_count', 0)),
                            'sales_total': int(t.get('total_sales', 0))})
        return {'shops': entries, 'totals': {'shops': len(entries), 'users': users_with_shop,
                                             'sales_total': sum(e['sales_total'] for e in entries)}}

    # -- writes -------------------------------------------------------------
    def create_shop(self, name, email, password):
        from app.core import Conflict
        created = False
        try:
            user = self.auth.get_user_by_email(email, app=self.app)
        except self.auth.UserNotFoundError:
            try:
                user = self.auth.create_user(email=email, password=password, email_verified=False, disabled=False, app=self.app)
            except self.auth.EmailAlreadyExistsError as e:
                raise Conflict('This email was registered just now. Try again.') from e
            created = True
        membership = self.db.collection('memberships').document(digest(user.uid))
        shop_id = str(uuid.uuid4())
        shop = self.db.collection('shops').document(shop_id)

        def work(tx):
            snap = membership.get(transaction=tx)
            if snap.exists:
                raise Conflict('This account already belongs to a shop.')
            tx.create(shop, {'name': name, 'created': _server_timestamp()})
            tx.create(membership, {'shop_id': shop_id, 'role': 'owner', 'active': True})

        try:
            _run_transaction(self.db, work)
        except BaseException:
            if created:  # never leave an orphan account with an admin-chosen password
                try:
                    self.auth.delete_user(user.uid, app=self.app)
                except Exception:
                    pass
            raise
        return {'shop_id': shop_id, 'name': name, 'created': dt.datetime.now(dt.timezone.utc).isoformat(),
                'members': [self._member(user, {'role': 'owner', 'active': True})],
                'products': 0, 'customers': 0, 'sales_total': 0, 'account_created': created}

    def set_disabled(self, actor, uid, disabled):
        if disabled and uid == actor:
            raise ValueError('You cannot disable your own account.')
        try:
            user = self.auth.get_user(uid, app=self.app)
        except self.auth.UserNotFoundError as e:
            raise LookupError('User not found.') from e
        ref = self.db.collection('memberships').document(digest(uid))
        snap = ref.get()
        membership = snap.to_dict() if snap.exists else None
        if not membership:
            raise LookupError('User has no shop membership.')
        if disabled:
            # Membership first: every shop request checks it, so access ends immediately.
            ref.update({'active': False})
            user = self.auth.update_user(uid, disabled=True, app=self.app)
            self.auth.revoke_refresh_tokens(uid, app=self.app)
        else:
            user = self.auth.update_user(uid, disabled=False, app=self.app)
            ref.update({'active': True})
        return self._member(user, {**membership, 'active': not disabled})

    def reset_password(self, uid, password):
        """Set a shop user's password and end their sessions (shop sessions check revocation)."""
        try:
            user = self.auth.get_user(uid, app=self.app)
        except self.auth.UserNotFoundError as e:
            raise LookupError('User not found.') from e
        # Platform admin accounts (any admin record, active or not, including your own) are
        # managed outside the panel, so one admin cannot take over another admin's account.
        if self.db.collection('platform_admins').document(digest(uid)).get().exists:
            raise PermissionError("Platform admin passwords can't be reset here.")
        snap = self.db.collection('memberships').document(digest(uid)).get()
        membership = snap.to_dict() if snap.exists else None
        if not membership:
            raise LookupError('User has no shop membership.')
        user = self.auth.update_user(uid, password=password, app=self.app)
        try:
            self.auth.revoke_refresh_tokens(uid, app=self.app)
        except Exception as e:
            raise SessionsNotRevoked() from e
        return self._member(user, membership)


class SessionsNotRevoked(Exception):
    """The password changed but existing sessions could not be ended."""


def _service():
    return AdminService(_security())


def _same_origin(request: Request):
    if not _security().origin_ok(request.headers.get('origin')):
        raise HTTPException(403, 'Invalid origin')


def _admin(request: Request):
    try:
        uid, email = _service().authenticate(request.cookies.get(ADMIN_COOKIE))
    except PermissionError:
        raise HTTPException(401, 'Admin sign-in required')
    return {'uid': uid, 'email': email}


def _audit(operation, actor, subject=None, status='ok'):
    fields = {'operation': operation, 'actor': actor}
    if subject is not None:
        fields['subject'] = subject
    if status != 'ok':
        fields['status'] = status
    emit('admin', **fields)


@router.post('/login', dependencies=[Depends(_same_origin)])
def admin_login(req: AdminLogin):
    try:
        uid, cookie, email = _service().login(req.email, req.password)
    except LoginLimit:
        raise HTTPException(429, 'Too many sign-in attempts. Try again shortly.', headers={'Retry-After': '300'})
    except PermissionError:
        emit('admin', operation='admin_login', status='rejected')
        raise HTTPException(401, 'Sign-in failed')
    _audit('admin_login', uid)
    response = JSONResponse({'email': email})
    response.set_cookie(ADMIN_COOKIE, cookie, max_age=ADMIN_SESSION_SECONDS, secure=True, httponly=True, samesite='strict', path='/')
    return response


@router.get('/session')
def admin_session(admin=Depends(_admin)):
    return {'email': admin['email']}


@router.post('/logout', dependencies=[Depends(_same_origin)])
def admin_logout(request: Request):
    cookie = request.cookies.get(ADMIN_COOKIE)
    if cookie:
        try:
            _audit('admin_logout', _service().logout(cookie))
        except PermissionError:
            pass  # already expired or revoked
    response = JSONResponse({'authenticated': False})
    response.delete_cookie(ADMIN_COOKIE, path='/', secure=True, httponly=True, samesite='strict')
    return response


@router.get('/overview')
def admin_overview(admin=Depends(_admin)):
    try:
        return _service().overview()
    except Exception:
        raise HTTPException(503, 'Overview is unavailable. Try again.')


@router.post('/shops', dependencies=[Depends(_same_origin)])
def admin_create_shop(req: CreateShop, admin=Depends(_admin)):
    from app.core import Conflict
    try:
        entry = _service().create_shop(req.shop_name, req.owner_email, req.owner_password)
    except Conflict as e:
        _audit('create_shop', admin['uid'], status='rejected')
        raise HTTPException(409, str(e))
    except ValueError:
        # firebase_admin rejects malformed email/password before any network call.
        _audit('create_shop', admin['uid'], status='rejected')
        raise HTTPException(400, 'The account service rejected this email or password.')
    except Exception:
        _audit('create_shop', admin['uid'], status='error')
        raise HTTPException(503, 'Could not create the shop. Nothing was saved; try again.')
    _audit('create_shop', admin['uid'], entry['members'][0]['uid'])
    return entry


def _set_disabled(admin, uid, disabled):
    operation = 'disable_user' if disabled else 'enable_user'
    try:
        member = _service().set_disabled(admin['uid'], uid, disabled)
    except ValueError as e:
        _audit(operation, admin['uid'], uid, status='rejected')
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except Exception:
        _audit(operation, admin['uid'], uid, status='error')
        raise HTTPException(503, 'Could not update the account. Refresh and check its status.')
    _audit(operation, admin['uid'], uid)
    return member


@router.post('/users/{uid}/disable', dependencies=[Depends(_same_origin)])
def admin_disable_user(uid: Uid, admin=Depends(_admin)):
    return _set_disabled(admin, uid, True)


@router.post('/users/{uid}/enable', dependencies=[Depends(_same_origin)])
def admin_enable_user(uid: Uid, admin=Depends(_admin)):
    return _set_disabled(admin, uid, False)


@router.post('/users/{uid}/password', dependencies=[Depends(_same_origin)])
def admin_reset_password(uid: Uid, req: ResetPassword, admin=Depends(_admin)):
    # The password is passed only to Firebase Auth: never logged, audited or returned.
    operation = 'reset_password'
    try:
        member = _service().reset_password(uid, req.password)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except PermissionError as e:
        _audit(operation, admin['uid'], uid, status='rejected')
        raise HTTPException(403, str(e))
    except SessionsNotRevoked:
        _audit(operation, admin['uid'], uid, status='error')
        raise HTTPException(503, 'The password was changed, but signing out existing sessions failed. Reset it again.')
    except ValueError:
        # firebase_admin rejects a malformed password before any network call.
        _audit(operation, admin['uid'], uid, status='rejected')
        raise HTTPException(400, 'The account service rejected this password.')
    except Exception:
        _audit(operation, admin['uid'], uid, status='error')
        raise HTTPException(503, 'Could not reset the password. Try again.')
    _audit(operation, admin['uid'], uid)
    return member
