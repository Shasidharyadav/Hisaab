"""Operator-only provisioning. No password or credential files accepted."""
import argparse, hashlib, uuid, os
import firebase_admin
from firebase_admin import auth
from google.cloud import firestore

def main():
    p=argparse.ArgumentParser();p.add_argument('--email',required=True);p.add_argument('--shop-id');p.add_argument('--role',choices=['owner','operator'],default='owner');a=p.parse_args()
    project=os.environ['GOOGLE_CLOUD_PROJECT']
    firebase_admin.initialize_app(options={'projectId':project})
    user=auth.get_user_by_email(a.email)
    if user.disabled: raise SystemExit('Firebase user is disabled')
    db=firestore.Client(project=project)
    shop_id=str(uuid.UUID(a.shop_id)) if a.shop_id else str(uuid.uuid4())
    shop=db.collection('shops').document(shop_id)
    if a.shop_id and not shop.get().exists: raise SystemExit('Existing shop not found')
    ref=db.collection('memberships').document(hashlib.sha256(user.uid.encode()).hexdigest())
    tx=db.transaction()
    @firestore.transactional
    def provision(t):
        if ref.get(transaction=t).exists: raise RuntimeError('Membership already exists; do not overwrite')
        if not a.shop_id: t.create(shop,{'created':firestore.SERVER_TIMESTAMP})
        t.create(ref,{'shop_id':shop_id,'role':a.role,'active':True})
    provision(tx)
    print('Provisioned shop:',shop_id)
if __name__=='__main__':main()
