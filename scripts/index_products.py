"""Operator-only, bounded catalogue index. Dry run unless --apply. No customer data."""
import argparse,os
from app.firestore_store import FirestoreStore,uid
from hisaab_agent.semantic import embedding,fingerprint
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--shop-id',required=True);p.add_argument('--limit',type=int,default=50);p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    if not 1<=a.limit<=100:p.error('Limit must be 1–100 products per run.')
    from google.cloud import firestore
    from google.cloud.firestore_v1.vector import Vector
    db=firestore.Client(project=os.environ['GOOGLE_CLOUD_PROJECT'])
    if not db.collection('shops').document(uid(a.shop_id)).get().exists:p.error('Unknown shop.')
    store=FirestoreStore(db,a.shop_id,'system:index')
    pending=[]
    for row in store.snapshot()['products']:
        ref=store.col('product_vectors').document(row['id'])
        current=ref.get()
        if not current.exists or current.to_dict().get('fingerprint')!=fingerprint(row['name']):
            pending.append((row,ref))
    selected=pending[:a.limit]
    print('Pending:',len(pending),'selected:',len(selected),'apply:',a.apply)
    if not a.apply:return
    for row,ref in selected:
        ref.set({'embedding':Vector(embedding(row['name'],'RETRIEVAL_DOCUMENT')),'fingerprint':fingerprint(row['name'])})
    print('Indexed:',len(selected))
if __name__=='__main__':main()
