"""Bounded observable tool events without arguments or model thoughts."""
import asyncio
import contextlib

from anyio import CancelScope

from hisaab_agent.tools import cancel_unpublished_draft


async def workflow_events(store, text, channel='text', timeout=60):
    from hisaab_agent.agent import run_command

    loop = asyncio.get_running_loop()
    progress_limit = 64
    queue = asyncio.Queue(maxsize=progress_limit + 1)
    unpublished_draft = None

    def enqueue(event):
        if queue.qsize() < progress_limit:
            queue.put_nowait(event)

    def relay(event):
        loop.call_soon_threadsafe(enqueue, {'type': 'progress', 'data': event})

    async def execute():
        nonlocal unpublished_draft
        try:
            result = await asyncio.wait_for(run_command(store, text, channel=channel, progress=relay), timeout)
            unpublished_draft = result.get('draft')
            loop.call_soon(queue.put_nowait, {'type': 'result', 'data': result})
        except TimeoutError:
            loop.call_soon(queue.put_nowait, {'type': 'error', 'message': 'Assistant timed out. Try a shorter request or use manual entry.'})
        except Exception:
            loop.call_soon(queue.put_nowait, {'type': 'error', 'message': 'Assistant could not complete this request. Try again or use manual entry.'})

    task = asyncio.create_task(execute())
    try:
        while True:
            event = await queue.get()
            yield event
            if event['type'] == 'result':
                unpublished_draft = None
                break
            if event['type'] == 'error':
                break
    finally:
        with CancelScope(shield=True):
            if not task.done():
                task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            if unpublished_draft:
                await asyncio.to_thread(cancel_unpublished_draft, store, unpublished_draft, channel)
