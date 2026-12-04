"""Run a read-only daily briefing for one explicitly configured shop (Cloud Run Job)."""
import argparse,asyncio,os
from google.cloud import firestore
from app.firestore_store import FirestoreStore,uid
from hisaab_agent.proactive import generate_briefing
async def run(shop_id):
    db=firestore.Client(project=os.environ['GOOGLE_CLOUD_PROJECT'])
    if not db.collection('shops').document(uid(shop_id)).get().exists:raise SystemExit('Shop does not exist.')
    store=FirestoreStore(db,shop_id,'system:proactive')
    if not store.claim_proactive_day():
        print('Daily briefing already claimed');return
    store.consume_ai_quota('text',int(os.getenv('HISAAB_AI_TEXT_DAILY','100')))
    result=await asyncio.wait_for(generate_briefing(store,channel='scheduled'),timeout=90)
    print('Generated workflow:',result['workflow']['workflow_id'])
    from hisaab_agent.cloud_services import enabled
    if enabled('NOTIFICATIONS'):
        from app.notifications import notify_briefing
        status=await asyncio.to_thread(notify_briefing,store)
        print('Notification delivery:',status)
    return result['workflow']['workflow_id']
def main():
    p=argparse.ArgumentParser();p.add_argument('--shop-id',required=True);a=p.parse_args()
    asyncio.run(run(a.shop_id))
if __name__=='__main__':main()
