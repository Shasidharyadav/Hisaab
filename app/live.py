"""Server-proxied native audio. Actual SDK connection requires configured Cloud ADC.
No financial commit tool is available to the model.
"""
import asyncio,os,json,time
from starlette.concurrency import run_in_threadpool
from app.core import Conflict
async def bridge(ws,store):
    await ws.accept()
    tasks=[]
    try:
        from google import genai
        from google.genai import types
        client=genai.Client(vertexai=True,project=os.environ['GOOGLE_CLOUD_PROJECT'],location=os.getenv('GOOGLE_CLOUD_LOCATION','us-central1'))
        config={'response_modalities':['AUDIO'],'input_audio_transcription':{},'output_audio_transcription':{},'system_instruction':'You are Hisaab. Understand Telugu, Hindi, English and mixed speech. Always use get_business_state to resolve exact IDs and units; never invent prices or stock. prepare_sale takes positive integer quantities in grams/ml/units and cash in paise; omit cash for full cash, use empty customer ID for walk-in. Clarify ambiguity. Read back the validated draft; the owner must confirm in UI. Never claim a draft is committed. For repayment and restock direct owner to the appropriate UI form.', 'tools':[{'function_declarations':[{'name':'get_business_state','description':'Read current catalogue and balances','parameters':{'type':'OBJECT','properties':{}}},{'name':'get_summary','description':'Read actual sales totals and low stock','parameters':{'type':'OBJECT','properties':{}}},{'name':'prepare_sale','description':'Prepare validated sale draft; never commits','parameters':{'type':'OBJECT','properties':{'customer_id':{'type':'STRING'},'items':{'type':'ARRAY','items':{'type':'OBJECT','properties':{'product_id':{'type':'STRING'},'quantity':{'type':'INTEGER'}},'required':['product_id','quantity']}},'cash_paise':{'type':'INTEGER'}},'required':['items']}}]}]}
        async with client.aio.live.connect(model=os.environ['GEMINI_LIVE_MODEL'],config=config) as session:
            await ws.send_json({'type':'ready'}); started=time.perf_counter(); sent_bytes=0; last_end=None; first_audio=None; first_draft=None
            async def receive_client():
                nonlocal sent_bytes,last_end,first_audio,first_draft
                while True:
                    m=await ws.receive()
                    if m['type']=='websocket.disconnect': return
                    if m.get('bytes') is not None:
                        data=m['bytes']; sent_bytes+=len(data)
                        if len(data)>65536 or sent_bytes>32000*300: raise ValueError('Audio session limit')
                        await session.send_realtime_input(audio=types.Blob(data=data,mime_type='audio/pcm;rate=16000'))
                    elif m.get('text') and json.loads(m['text']).get('type')=='end_audio':
                        last_end=time.perf_counter(); first_audio=None; first_draft=None
                        await session.send_realtime_input(audio_stream_end=True)
            async def receive_model():
                nonlocal first_audio,first_draft
                while True:
                    async for message in session.receive():
                        if message.tool_call:
                            responses=[]
                            for call in message.tool_call.function_calls:
                                try:
                                    if call.name=='get_business_state':
                                        s=await run_in_threadpool(store.snapshot); result={'products':s['products'],'customers':s['customers']}
                                    elif call.name=='get_summary': result=await run_in_threadpool(store.summary)
                                    elif call.name=='prepare_sale':
                                        args=dict(call.args or {}); args['customer_id']=args.get('customer_id') or None
                                        draft=await run_in_threadpool(store.prepare,args); result={'draft_id':draft['draft_id'],'preview':draft['preview']}
                                        if last_end is not None and first_draft is None: first_draft=round((time.perf_counter()-last_end)*1000,2)
                                        await ws.send_json({'type':'draft','data':draft})
                                    else: result={'error':'Tool not allowed'}
                                except (Conflict,ValueError,TypeError,KeyError) as e: result={'error':str(e)}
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
                                await run_in_threadpool(store.record_telemetry,metric); await ws.send_json({'type':'turn_complete','metric':metric})
            tasks=[asyncio.create_task(receive_client()),asyncio.create_task(receive_model())]
            done,pending=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            for t in done: t.result()
    except Exception:
        try: await ws.send_json({'type':'error','text':'Live connection failed. Check Cloud project, model entitlement and ADC.'}); await ws.close()
        except Exception: pass
    finally:
        for task in tasks: task.cancel()
        if tasks: await asyncio.gather(*tasks,return_exceptions=True)
