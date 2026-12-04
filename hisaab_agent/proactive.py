"""Read-only daily owner briefing. No messages, orders or financial writes."""
import asyncio,datetime as dt
from hisaab_agent.agent import run_command
async def generate_briefing(store,channel='briefing'):
    result=await run_command(store,'Review actual stock and credit risk, and recorded sales trends. Use get_business_alerts and relevant read-only specialists. Give a concise owner action list. Do not prepare or execute any writes.',channel=channel,read_only=True)
    briefing={'reply':result['reply'],'workflow_id':result['workflow']['workflow_id'],'generated_at':dt.datetime.now(dt.timezone.utc).isoformat(),'observations':result.get('observations',[])}
    await asyncio.to_thread(store.save_briefing,briefing)
    return {**result,'briefing':briefing}
