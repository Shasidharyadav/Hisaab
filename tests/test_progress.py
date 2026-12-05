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


def test_disconnected_stream_cancels_queued_draft(tmp_path, monkeypatch):
    import pytest

    from app.core import Conflict, Store

    store = Store(tmp_path / 'disconnect.sqlite3')
    product = store.add_product('QA item', 'unit', 500, 10, 0)
    draft = store.prepare({'items': [{'product_id': product['id'], 'quantity': 1}]})

    async def scenario():
        ready = asyncio.Event()

        async def fake(store, text, channel, progress):
            progress({'tool': 'prepare_sale_by_name'})
            ready.set()
            return {'draft': draft, 'reply': 'A draft is ready.'}

        monkeypatch.setattr(agent, 'run_command', fake)
        events = workflow_events(store, 'test')
        assert (await anext(events))['type'] == 'progress'
        await ready.wait()
        await asyncio.sleep(0)
        await events.aclose()

    asyncio.run(scenario())
    with pytest.raises(Conflict, match='Invalid confirmation'):
        store.commit(draft['draft_id'], True, draft['confirmation_token'])
