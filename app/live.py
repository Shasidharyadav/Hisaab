"""Optional Gemini Live integration starter. Requires cloud credentials; not cloud-tested.
Client: raw mono PCM16 LE 16kHz input, 24kHz output. JSON end_audio, transcript and draft events.
The model has no commit tool; explicit approval is a separate HTTP operation.
"""
import asyncio, os, json
async def bridge(ws,store):
    await ws.accept()
    try:
        from google import genai
        from google.genai import types
        client=genai.Client(vertexai=True,project=os.environ['GOOGLE_CLOUD_PROJECT'],location=os.getenv('GOOGLE_CLOUD_LOCATION','us-central1'))
        config={'response_modalities':['AUDIO'],'input_audio_transcription':{},'output_audio_transcription':{},'system_instruction':'You are Hisaab. Understand Telugu, Hindi and English and code-switching. Use get_business_state to resolve exact IDs, prices and stock. Call prepare_sale with grams or millilitres and integer paise. Clarify ambiguity. Read back the draft; owner must use Confirm in the app. Never claim a draft is committed.', 'tools':[{'function_declarations':[{'name':'get_business_state','description':'Read demo catalogue and balances','parameters':{'type':'OBJECT','properties':{}}},{'name':'prepare_sale','description':'Prepare a validated sale draft; never commits','parameters':{'type':'OBJECT','properties':{'customer_id':{'type':'STRING'},'items':{'type':'ARRAY','items':{'type':'OBJECT','properties':{'product_id':{'type':'STRING'},'quantity':{'type':'INTEGER'}},'required':['product_id','quantity']}},'cash_paise':{'type':'INTEGER'}},'required':['customer_id','items','cash_paise']}}]}]}
        async with client.aio.live.connect(model=os.environ['GEMINI_LIVE_MODEL'],config=config) as session:
            async def receive_client():
                while True:
                    m=await ws.receive()
                    if m['type']=='websocket.disconnect': return
                    if m.get('bytes') is not None:
                        await session.send_realtime_input(audio=types.Blob(data=m['bytes'],mime_type='audio/pcm;rate=16000'))
                    elif m.get('text') and json.loads(m['text']).get('type')=='end_audio':
                        await session.send_realtime_input(audio_stream_end=True)
            async def receive_model():
                while True:
                    async for message in session.receive():
                        if message.tool_call:
                            responses=[]
                            for call in message.tool_call.function_calls:
                                try:
                                    if call.name=='get_business_state': result=store.snapshot()
                                    elif call.name=='prepare_sale':
                                        result=store.prepare(dict(call.args or {})); await ws.send_json({'type':'draft','data':result})
                                    else: result={'error':'Tool not allowed'}
                                except Exception as exc: result={'error':str(exc)}
                                responses.append(types.FunctionResponse(id=call.id,name=call.name,response=result))
                            await session.send_tool_response(function_responses=responses)
                        sc=message.server_content
                        if sc:
                            for key in ('input_transcription','output_transcription'):
                                t=getattr(sc,key,None)
                                if t and t.text: await ws.send_json({'type':key,'text':t.text})
                            if sc.interrupted: await ws.send_json({'type':'interrupted'})
                            if sc.turn_complete: await ws.send_json({'type':'turn_complete'})
                        if message.data: await ws.send_bytes(message.data)
            tasks=[asyncio.create_task(receive_client()),asyncio.create_task(receive_model())]
            done,pending=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            for task in pending: task.cancel()
            await asyncio.gather(*pending,return_exceptions=True)
            for task in done: task.result()
    except Exception:
        try: await ws.send_json({'type':'error','text':'Gemini Live connection failed. Check server configuration.'}); await ws.close()
        except Exception: pass
