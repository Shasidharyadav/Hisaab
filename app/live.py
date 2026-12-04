"""Server-proxied native audio. Actual SDK connection requires configured Cloud ADC.
No financial commit tool is available to the model.
"""
import asyncio,os,json,time
from starlette.concurrency import run_in_threadpool
from app.core import Conflict
from app.observability import observed,emit,model_usage,record_telemetry_safely
@observed('provider','gemini_live_session')
async def bridge(ws,store):
    await ws.accept()
    tasks=[];client=None
    try:
        from google import genai
        from google.genai import types
        client=genai.Client(vertexai=True,project=os.environ['GOOGLE_CLOUD_PROJECT'],location=os.getenv('GOOGLE_CLOUD_LOCATION','us-central1'))
        from hisaab_agent.progress import workflow_events
        config={'response_modalities':['AUDIO'],'input_audio_transcription':{},'output_audio_transcription':{},
            'system_instruction':'You are Hisaab. Delegate every business request to run_business_workflow with the complete instruction and relevant conversation context. Never invent shop data. Understand English, Telugu, Hindi, Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati and Punjabi, including mixed speech. Read returned facts or draft summary in the user’s language. Preserve exact amounts and business names. Ask for clarification. Only the owner commits in the app.',
            'tools':[{'function_declarations':[{'name':'run_business_workflow','description':'Invoke the same ADK orchestrator as typed commands. Returns facts or a reviewable draft; never commits.','parameters':{'type':'OBJECT','properties':{'instruction':{'type':'STRING'}},'required':['instruction']}}]}]}
        async with client.aio.live.connect(model=os.environ['GEMINI_LIVE_MODEL'],config=config) as session:
            await ws.send_json({'type':'ready'}); started=time.perf_counter(); sent_bytes=0; last_end=None; first_audio=None; first_draft=None;workflow_count=0
            async def receive_client():
                nonlocal sent_bytes,last_end,first_audio,first_draft
                while True:
                    m=await ws.receive()
                    if m['type']=='websocket.disconnect': return
                    if m.get('bytes') is not None:
                        data=m['bytes']; sent_bytes+=len(data)
                        if len(data)%2 or len(data)>65536 or sent_bytes>32000*300: raise ValueError('Audio session limit')
                        await session.send_realtime_input(audio=types.Blob(data=data,mime_type='audio/pcm;rate=16000'))
                    elif m.get('text') and json.loads(m['text']).get('type')=='end_audio':
                        last_end=time.perf_counter(); first_audio=None; first_draft=None
                        await session.send_realtime_input(audio_stream_end=True)
            async def receive_model():
                nonlocal first_audio,first_draft,workflow_count
                while True:
                    async for message in session.receive():
                        if message.tool_call:
                            responses=[]
                            for call in message.tool_call.function_calls:
                                try:
                                    if call.name!='run_business_workflow':result={'error':'Tool not allowed'}
                                    else:
                                        instruction=dict(call.args or {}).get('instruction','')
                                        if not isinstance(instruction,str) or not 1<=len(instruction.strip())<=4000:raise Conflict('Clarify instruction.')
                                        if workflow_count>=4:raise Conflict('Workflow budget reached; start a new session.')
                                        workflow_count+=1
                                        outcome=None
                                        async for event in workflow_events(store,instruction,channel='voice'):
                                            if event['type']=='progress':await ws.send_json({'type':'workflow_progress','data':event['data']})
                                            elif event['type']=='result':outcome=event['data']
                                            elif event['type']=='error':raise Conflict(event['message'])
                                        if outcome is None:raise Conflict('Workflow ended without a result.')
                                        draft=outcome['draft'];result={'reply':outcome['reply'],'workflow_id':outcome['workflow']['workflow_id']}
                                        if outcome.get('observations'):
                                            serialized=json.dumps(outcome['observations'],ensure_ascii=False)
                                            result['observations_json']=serialized[:12000]
                                            result['observations_truncated']=len(serialized)>12000
                                        if draft:
                                            result['draft']={k:v for k,v in draft.items() if k!='confirmation_token'}
                                            if last_end is not None and first_draft is None:first_draft=round((time.perf_counter()-last_end)*1000,2)
                                            await ws.send_json({'type':'draft','data':draft})
                                        await ws.send_json({'type':'workflow','data':outcome['workflow']})
                                except Conflict as e: result={'error':str(e)}
                                except (ValueError,TypeError,KeyError): result={'error':'Invalid workflow input; clarify the request.'}
                                except Exception: result={'error':'Business workflow failed; try again or use manual review.'}
                                responses.append(types.FunctionResponse(id=call.id,name=call.name,response=result))
                            await session.send_tool_response(function_responses=responses)
                        if message.data:
                            if last_end is not None and first_audio is None: first_audio=round((time.perf_counter()-last_end)*1000,2)
                            await ws.send_bytes(message.data)
                        sc=message.server_content
                        if sc:
                            for key in ('input_transcription','output_transcription'):
                                t=getattr(sc,key,None)
                                if t and t.text: await ws.send_json({'type':key,'text':t.text})
                            if sc.interrupted: await ws.send_json({'type':'interrupted'})
                            if sc.turn_complete:
                                metric={'kind':'gemini_live_turn','model':os.environ['GEMINI_LIVE_MODEL'],'server_end_to_first_audio_ms':first_audio,'server_end_to_draft_ms':first_draft,'session_input_audio_seconds':sent_bytes/32000,'session_elapsed_ms':round((time.perf_counter()-started)*1000,2)}
                                usage=getattr(message,'usage_metadata',None)
                                if usage: metric['provider_usage']=usage.model_dump(mode='json',exclude_none=True)
                                emit('provider',operation='gemini_live_turn',channel='voice',first_audio_ms=first_audio,first_draft_ms=first_draft,audio_seconds=sent_bytes/32000,**model_usage([usage.model_dump(mode='json',exclude_none=True)] if usage else []));await run_in_threadpool(record_telemetry_safely,store,metric); await ws.send_json({'type':'turn_complete','metric':metric})
            tasks=[asyncio.create_task(receive_client()),asyncio.create_task(receive_model())]
            done,pending=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            for t in done: t.result()
    except Exception:
        emit('provider',operation='gemini_live_failure',status='error',channel='voice')
        try: await ws.send_json({'type':'error','text':'Live connection failed. Check Cloud project, model entitlement and ADC.'}); await ws.close(code=1011)
        except Exception: pass
    finally:
        for task in tasks: task.cancel()
        if tasks: await asyncio.gather(*tasks,return_exceptions=True)
        if client is not None:
            try:await client.aio.aclose()
            except Exception:emit('provider',operation='gemini_live_cleanup',status='error')
            try:client.close()
            except Exception:pass
