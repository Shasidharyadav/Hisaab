"""Explicit device registration; notifications contain no business or customer data."""
import hashlib,datetime as dt,re
from app.core import Conflict

def token_key(token):
    if not isinstance(token,str) or not 20<=len(token)<=4096 or not re.fullmatch(r'[A-Za-z0-9_:.\-]+',token):
        raise Conflict('Invalid notification token.')
    return hashlib.sha256(token.encode()).hexdigest()

def register(store,principal,token):
    from app.firestore_store import now,get
    if principal.role!='owner' or principal.uid!=store.actor or principal.shop_id!=store.shop.id:
        raise Conflict('Only the authorized shop owner can enable reminders.')
    key=token_key(token)
    ref=store.col('notification_devices').document(key)
    def work(tx):
        old=get(ref,tx)
        if old and old['uid']!=principal.uid:raise Conflict('Device is registered to another owner.')
        # Count is bounded for this shop; no raw device token in responses/logs.
        existing=list(store.col('notification_devices').limit(21).stream(transaction=tx))
        active=[s for s in existing if s.to_dict().get('delete_at')>now()]
        if len(existing)>20:raise Conflict('Notification device limit reached. Remove an old registration.')
        if not old and len(active)>=20:raise Conflict('Notification device limit reached. Remove an old registration.')
        for s in existing:
            if s.id!=key and s.to_dict().get('delete_at')<=now():tx.delete(s.reference)
        tx.set(ref,{'uid':principal.uid,'token':token,'delete_at':now()+dt.timedelta(days=7)})
    store.tx(work)
    return {'enabled':True}

def unregister(store,principal,token):
    from app.firestore_store import get
    ref=store.col('notification_devices').document(token_key(token))
    def work(tx):
        old=get(ref,tx)
        if old and old['uid']==principal.uid:tx.delete(ref)
    store.tx(work)
    return {'enabled':False}

def recipients(store):
    from app.firestore_store import now
    result=[]
    for snap in store.col('notification_devices').limit(20).stream():
        row=snap.to_dict()
        if row['delete_at']<=now():continue
        membership=store.db.collection('memberships').document(hashlib.sha256(row['uid'].encode()).hexdigest()).get()
        m=membership.to_dict() if membership.exists else {}
        if m.get('active') is True and m.get('role')=='owner' and m.get('shop_id')==store.shop.id:
            result.append((snap.reference,row['token']))
    return result

def notify_briefing(store):
    import firebase_admin
    from firebase_admin import messaging
    try:app=firebase_admin.get_app()
    except ValueError:app=firebase_admin.initialize_app()
    rows=recipients(store)
    if not rows:return {'sent':0,'failed':0}
    response=messaging.send_each_for_multicast(messaging.MulticastMessage(tokens=[token for _,token in rows],notification=messaging.Notification(title='Hisaab',body='Your daily business briefing is ready.'),data={'type':'briefing_ready'}),app=app)
    for (ref,token),result in zip(rows,response.responses):
        if isinstance(result.exception,messaging.UnregisteredError):
            # Token is no longer usable. Do not retry or disclose it.
            ref.delete()
    return {'sent':response.success_count,'failed':response.failure_count}
