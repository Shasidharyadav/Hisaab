from app.observability import observed,record_telemetry_safely
"""Optional Gemini Enterprise Agent Runtime planner adapter.

Only an instruction and bounded remembered references are sent. All business
tools, data access and approval tokens stay in the authenticated API.
"""
import asyncio,os,re,time,uuid
from app.core import Conflict
from hisaab_agent.planner import parse_plan,execute_plan,planner_instruction
from hisaab_agent.tools import ToolRegistry, references_note, remembered_references

RESOURCE=re.compile(r'^projects/[^/]+/locations/([^/]+)/reasoningEngines/[^/]+$')
async def remote_plan(resource,prompt):
    import vertexai
    m=RESOURCE.fullmatch(resource)
    if not m:raise Conflict('Invalid Agent Runtime resource.')
    project=os.environ['GOOGLE_CLOUD_PROJECT']
    allowed_project=os.getenv('HISAAB_RUNTIME_PROJECT') or project
    if resource.split('/')[1]!=allowed_project:raise Conflict('Agent Runtime project not allowed.')
    client=vertexai.Client(project=allowed_project,location=m.group(1))
    remote=await asyncio.to_thread(client.agent_engines.get,name=resource)
    chunks=[]
    # A fresh opaque user key prevents managed conversation reuse across tenants.
    async for event in remote.async_stream_query(user_id=uuid.uuid4().hex,message=prompt):
        if not isinstance(event,dict):
            event=event.model_dump(mode='json',exclude_none=True)
        content=event.get('content') or {}
        if event.get('author')=='hisaab_managed_planner':
            for part in content.get('parts',[]):
                if part.get('text') and not part.get('thought'):chunks.append(part['text'])
        if sum(map(len,chunks))>16000:raise Conflict('Managed plan too large.')
    return parse_plan(''.join(chunks))

@observed('provider','managed_agent')
async def run_managed(store,text,channel,read_only=False,progress=None):
    memory=await asyncio.to_thread(store.load_agent_context)
    refs=await asyncio.to_thread(remembered_references,store,memory)
    registry=ToolRegistry(store,channel,memory,read_only=read_only,progress=progress)
    start=time.perf_counter()
    try:
        registry.reserve_model_call('hisaab_managed_planner')
        prompt=planner_instruction(registry)+'\n'+references_note(refs)+'\nOwner request: '+text
        plan=await asyncio.wait_for(remote_plan(os.environ['HISAAB_RUNTIME_RESOURCE'],prompt),timeout=40)
        outcome=await asyncio.to_thread(execute_plan,registry,plan)
        record=await asyncio.to_thread(registry.finish)
        elapsed=round((time.perf_counter()-start)*1000,2)
        await asyncio.to_thread(record_telemetry_safely,store,{'kind':'managed_plan','channel':channel,'elapsed_ms':elapsed,'workflow_id':record['workflow_id']})
        # Structured observations are authoritative. Do not invent a natural-language answer.
        if outcome['clarification']:reply=outcome['clarification']
        elif registry.draft:reply='A validated draft is ready for owner review.'
        else:reply='Workflow completed. Review the recorded tool results below.'
        return {'reply':reply,'draft':registry.draft,'undo_candidate':registry.undo_candidate,'workflow':record,'elapsed_ms':elapsed,'observations':outcome['results']}
    except (Exception,asyncio.CancelledError):
        await asyncio.to_thread(registry.discard_pending)
        await asyncio.to_thread(registry.finish,'failed')
        raise
