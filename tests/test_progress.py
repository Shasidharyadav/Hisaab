import asyncio
from hisaab_agent import agent
from hisaab_agent.progress import workflow_events
def test_stream_order(monkeypatch):
    async def fake(store,text,channel,progress):
        progress({'agent':'sales_agent','status':'running'})
        progress({'agent':'sales','tool':'get_recent_sales','status':'ok','step':1,'elapsed_ms':1})
        await asyncio.sleep(0)
        return {'reply':'test response','draft':None}
    monkeypatch.setattr(agent,'run_command',fake)
    async def collect():
        return [x async for x in workflow_events(None,'test')]
    events=asyncio.run(collect())
    assert [x['type'] for x in events]==['progress','progress','result']
def test_stream_error_redacted(monkeypatch):
    async def fail(*args,**kwargs):raise RuntimeError('sensitive provider detail')
    monkeypatch.setattr(agent,'run_command',fail)
    async def collect():return [x async for x in workflow_events(None,'test')]
    events=asyncio.run(collect())
    assert events[0]['type']=='error'
    assert 'sensitive' not in events[0]['message']
