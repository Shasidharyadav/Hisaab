"""Production authentication and tenant resolution. No caller-supplied tenant IDs."""
import os, re, datetime as dt, hashlib
from dataclasses import dataclass
from urllib.parse import urlsplit
from app.core import Conflict
from app.auth_guard import AuthGuard,LoginLimit

COOKIE='__Host-hisaab'
SESSION_SECONDS=8*3600

_LOOPBACK_HOST = re.compile(r'(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?', re.IGNORECASE)

def local_request_allowed(headers, *, browser_origin_required):
    host = headers.get('host', '')
    if not _LOOPBACK_HOST.fullmatch(host):
        return False
    origin = headers.get('origin')
    configured = os.getenv('HISAAB_LOCAL_ORIGIN')
    if configured and host != urlsplit(configured).netloc:
        return False
    if not browser_origin_required:
        return True
    expected = configured or f'http://{host.lower()}'
    if origin is not None or configured:
        return origin == expected
    # Command-line clients omit Fetch Metadata and Origin.
    return headers.get('sec-fetch-site') in (None, 'same-origin')

@dataclass(frozen=True)
class Principal:
    uid:str
    shop_id:str
    role:str

class Security:
    def __init__(self):
        self.mode=os.getenv('HISAAB_MODE','local')
        if self.mode not in ('local','production'): raise RuntimeError('Invalid HISAAB_MODE')
        if os.getenv('K_SERVICE') and self.mode!='production': raise RuntimeError('Cloud Run requires production mode')
        self.production=self.mode=='production'
        if not self.production: return
        required=['GOOGLE_CLOUD_PROJECT','HISAAB_ORIGIN','FIREBASE_WEB_API_KEY','GEMINI_LIVE_MODEL','GEMINI_PLANNER_MODEL']
        if any(not os.getenv(x) for x in required): raise RuntimeError('Missing production configuration')
        origin=urlsplit(os.environ['HISAAB_ORIGIN'])
        if origin.scheme!='https' or not origin.netloc or origin.path or origin.query or origin.fragment or origin.username: raise RuntimeError('HISAAB_ORIGIN must be an HTTPS origin without trailing slash')
        self.origin=os.environ['HISAAB_ORIGIN']
        if os.getenv('FIRESTORE_EMULATOR_HOST') or os.getenv('FIREBASE_AUTH_EMULATOR_HOST'): raise RuntimeError('Emulators are forbidden in production')
        self.text_limit=int(os.getenv('HISAAB_AI_TEXT_DAILY','100'));self.live_limit=int(os.getenv('HISAAB_AI_LIVE_DAILY','30'))
        if not 1<=self.text_limit<=1000 or not 1<=self.live_limit<=200: raise RuntimeError('Invalid AI quotas')
        import firebase_admin
        from firebase_admin import auth
        from google.cloud import firestore
        project=os.environ['GOOGLE_CLOUD_PROJECT']
        try: self.firebase=firebase_admin.get_app()
        except ValueError: self.firebase=firebase_admin.initialize_app(options={'projectId':project})
        self.auth=auth;self.db=firestore.Client(project=project);self.guard=AuthGuard(self.db)
    def origin_ok(self,origin):
        return not self.production or origin==self.origin
    def membership(self,uid):
        from app.firestore_store import uid as shop_uuid
        if not isinstance(uid,str) or not uid: raise PermissionError('Invalid identity')
        snap=self.db.collection('memberships').document(hashlib.sha256(uid.encode()).hexdigest()).get()
        m=snap.to_dict() if snap.exists else None
        if not m or m.get('active') is not True or m.get('role') not in ('owner','operator'): raise PermissionError('No authorized shop')
        return Principal(uid,shop_uuid(m['shop_id']),m['role'])
    def authenticate(self,cookie):
        if not isinstance(cookie,str) or not cookie or len(cookie)>8192: raise PermissionError('Sign in required')
        try: claims=self.auth.verify_session_cookie(cookie,check_revoked=True,app=self.firebase)
        except Exception as e: raise PermissionError('Session invalid or expired') from e
        if self.guard.revoked(cookie):raise PermissionError('Session invalid or expired')
        return self.membership(claims['uid'])
    def revoke_session(self,cookie):
        self.authenticate(cookie)
        self.guard.revoke(cookie)
    def login(self,email,password):
        import httpx
        self.guard.consume(email)
        try:
            response=httpx.post('https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword',params={'key':os.environ['FIREBASE_WEB_API_KEY']},json={'email':email,'password':password,'returnSecureToken':True},timeout=12)
            if response.status_code!=200: raise PermissionError('Sign-in failed')
            token=response.json()['idToken']
            claims=self.auth.verify_id_token(token,check_revoked=True,app=self.firebase)
            self.membership(claims['uid'])
            return self.auth.create_session_cookie(token,expires_in=dt.timedelta(seconds=SESSION_SECONDS),app=self.firebase)
        except PermissionError: raise
        except Exception as e: raise PermissionError('Sign-in failed') from e
    def store_for(self,p):
        from app.firestore_store import FirestoreStore
        return FirestoreStore(self.db,p.shop_id,p.uid,role=p.role)
