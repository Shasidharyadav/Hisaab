"""Distributed login limits and individual session revocation.
No IP trust, raw email, password or session token in Firestore.
"""
import datetime as dt, hashlib, os
WINDOW=300
def digest(value):return hashlib.sha256(value.encode()).hexdigest()
class LoginLimit(Exception):pass
def now():return dt.datetime.now(dt.timezone.utc)
class AuthGuard:
    def __init__(self,db):
        self.db=db
        self.account_limit=int(os.getenv('HISAAB_LOGIN_ACCOUNT_LIMIT','10'))
        self.global_limit=int(os.getenv('HISAAB_LOGIN_GLOBAL_LIMIT','300'))
        if not 1<=self.account_limit<=50 or not self.account_limit<=self.global_limit<=3000:
            raise RuntimeError('Invalid login quotas')
    def consume(self,email):
        from google.cloud import firestore
        instant=now();window=int(instant.timestamp())//WINDOW
        expires=instant+dt.timedelta(days=1)
        collection=self.db.collection('auth_login_limits')
        refs=[collection.document(f'{window}-global'),collection.document(f'{window}-'+digest(email.strip().casefold()))]
        limits=[self.global_limit,self.account_limit]
        @firestore.transactional
        def reserve(tx):
            rows=[r.get(transaction=tx) for r in refs]
            counts=[int(s.to_dict().get('count',0)) if s.exists else 0 for s in rows]
            if any(n>=limit for n,limit in zip(counts,limits)):raise LoginLimit()
            for ref,n in zip(refs,counts):tx.set(ref,{'count':n+1,'delete_at':expires})
        reserve(self.db.transaction())
    def revoked(self,token):
        s=self.db.collection('revoked_sessions').document(digest(token)).get()
        return s.exists
    def revoke(self,token):
        # Max session duration is eight hours; retain for an additional hour.
        self.db.collection('revoked_sessions').document(digest(token)).set({'delete_at':now()+dt.timedelta(hours=9)})
