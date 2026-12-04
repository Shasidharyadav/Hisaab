"""Bounded observable tool events; no arguments, tokens or model thoughts."""
import asyncio,contextlib
async def workflow_events(store,text,channel='text',timeout=60):
    from hisaab_agent.agent import run_command
    loop=asyncio.get_running_loop();queue=asyncio.Queue(maxsize=64)
    def enqueue(event):
        if not queue.full():queue.put_nowait(event)
    def relay(event):loop.call_soon_threadsafe(enqueue,{'type':'progress','data':event})
    async def execute():
        try:
            result=await asyncio.wait_for(run_command(store,text,channel=channel,progress=relay),timeout=timeout)
            await queue.put({'type':'result','data':result})
        except asyncio.CancelledError:raise
        except Exception:await queue.put({'type':'error','message':'Assistant could not complete this request. Try again or use manual entry.'})
    task=asyncio.create_task(execute())
    try:
        while True:
            event=await queue.get()
            yield event
            if event['type'] in ('result','error'):break
    finally:
        if not task.done():task.cancel()
        with contextlib.suppress(asyncio.CancelledError):await task
