"""ADK uses actual read and prepare tools; the model never receives the commit capability."""
import os, time, uuid
def make_agent(store):
    from google.adk.agents import Agent
    drafts=[]
    def get_business_state()->dict:
        """Read current catalogue, customers and balances; use exact IDs."""
        state=store.snapshot()
        return {'products':state['products'],'customers':state['customers']}
    def get_summary()->dict:
        """Read actual business totals and low stock."""
        return store.summary()
    def prepare_sale(customer_id:str,items:list[dict],cash_paise:int|None=None)->dict:
        """Prepare but do not commit a sale. Items are product_id and integer quantity (grams, ml or units). Empty customer ID means walk-in. Null cash means full cash payment."""
        try:
            result=store.prepare({'customer_id':customer_id or None,'items':items,'cash_paise':cash_paise}); drafts.append(result)
            return {'draft_id':result['draft_id'],'preview':result['preview']}
        except (ValueError,KeyError,TypeError) as e: return {'error':str(e)}
    agent=Agent(name='hisaab',model=os.environ['GEMINI_PLANNER_MODEL'],instruction='You are a multilingual business workflow agent. First read business state, resolve names to exact IDs and clarify ambiguity. Only use registered tools. Prices are integer paise, quantities in catalogue units. Prepare sale and read back actual result; owner approves only in UI. Never claim that a draft is committed. For repayment and restock direct owner to the manual form. Do not invent data.',tools=[get_business_state,get_summary,prepare_sale])
    return agent,drafts
async def run_command(store,text):
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types
    os.environ.setdefault('GOOGLE_GENAI_USE_VERTEXAI','true')
    agent,drafts=make_agent(store); sessions=InMemorySessionService()
    sid=str(uuid.uuid4()); await sessions.create_session(app_name='hisaab',user_id='owner',session_id=sid)
    runner=Runner(agent=agent,app_name='hisaab',session_service=sessions)
    replies=[]; start=time.perf_counter()
    async for event in runner.run_async(user_id='owner',session_id=sid,new_message=types.Content(role='user',parts=[types.Part(text=text)])):
        if event.is_final_response() and event.content:
            replies.extend(p.text for p in event.content.parts if p.text)
    elapsed=round((time.perf_counter()-start)*1000,2)
    store.record_telemetry({'kind':'adk_command','elapsed_ms':elapsed,'draft_count':len(drafts)})
    return {'reply':'\n'.join(replies),'draft':drafts[-1] if drafts else None,'elapsed_ms':elapsed}
