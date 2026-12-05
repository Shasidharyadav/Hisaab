"""Local real storage + deterministic tools. No fabricated runtime AI responses."""
import json,uuid,base64
import pytest
from app.core import Store,Conflict
from hisaab_agent.tools import ToolRegistry,DOMAINS
from hisaab_agent.planner import Plan,parse_plan,execute_plan
from hisaab_agent.documents import decode_image
@pytest.fixture
def data(tmp_path):
    s=Store(tmp_path/'agent.sqlite3')
    p=s.add_product('Rice','g',6000,5000,3500)
    c=s.add_customer('Ravi',100000)
    return s,p,c
def test_registry_and_no_commit_tool(data):
    s,p,c=data;r=ToolRegistry(s)
    assert {entry[0] for entry in r.functions.values()} == set(DOMAINS)
    assert "prepare_sale" in r.functions and "prepare_sale_by_name" in r.interactive_tools()
    assert not any('commit' in k or 'execute' in k for k in r.functions)
    x=r.invoke('search_products',{'query':'Rice'})
    assert x['matches'][0]['id']==p['id'] and not x['ambiguous']
    before=s.snapshot()
    d=r.invoke('prepare_sale',{'customer_id':c['id'],'items':[{'product_id':p['id'],'quantity':2000}],'cash_paise':10000})
    assert d['preview']['total']==12000 and 'confirmation_token' not in d
    assert s.snapshot()==before
    assert r.draft['confirmation_token']
    assert r.invoke('commit',{})['error']
    s.commit(r.draft['draft_id'],True,r.draft['confirmation_token'])
    assert s.summary()['outstanding']==2000
    r.finish();assert s.workflows()[0]['steps']
    assert s.load_agent_context()['last_customer_id']==c['id']
    assert 'confirmation_token' not in json.dumps(s.workflows())
def test_movement_review_replay_and_stale(data):
    s,p,c=data;r=ToolRegistry(s)
    d=r.invoke('prepare_restock',{'product_id':p['id'],'quantity':1000})
    assert d['preview']['new_value']==6000 and s.snapshot()['products'][0]['stock']==5000
    t=r.draft
    with pytest.raises(Conflict):s.commit_action(t['draft_id'],False,t['confirmation_token'])
    with pytest.raises(Conflict):s.commit_action(t['draft_id'],True,'wrong')
    result=s.commit_action(t['draft_id'],True,t['confirmation_token'])
    assert result==s.commit_action(t['draft_id'],True,t['confirmation_token'])
    assert s.snapshot()['products'][0]['stock']==6000
    d=s.prepare_action('restock',p['id'],100)
    s.movement('restock',p['id'],10,str(uuid.uuid4()),True)
    with pytest.raises(Conflict):s.commit_action(d['draft_id'],True,d['confirmation_token'])
def test_repayment_and_discard(data):
    s,p,c=data;d=s.prepare({'customer_id':c['id'],'items':[{'product_id':p['id'],'quantity':2000}],'cash_paise':10000})
    s.commit(d['draft_id'],True,d['confirmation_token'])
    r=ToolRegistry(s);x=r.invoke('prepare_repayment',{'customer_id':c['id'],'amount_paise':1000})
    assert x['preview']['can_confirm']
    first=r.draft
    r.invoke('prepare_repayment',{'customer_id':c['id'],'amount_paise':500})
    with pytest.raises(Conflict):s.commit_action(first['draft_id'],True,first['confirmation_token'])
    d=r.draft;s.commit_action(d['draft_id'],True,d['confirmation_token'])
    assert s.summary()['outstanding']==1500
    blocked=s.prepare_action('repayment',c['id'],2000)
    assert not blocked['preview']['can_confirm']
    with pytest.raises(Conflict):s.commit_action(blocked['draft_id'],True,blocked['confirmation_token'])
def test_read_only_and_limits(data):
    s,p,c=data;r=ToolRegistry(s,read_only=True,max_calls=2)
    assert r.invoke('prepare_restock',{'product_id':p['id'],'quantity':2})['error']
    assert r.invoke('get_summary',{})['sale_count']==0
    assert r.invoke('get_business_alerts',{})['error']
    assert r.draft is None
    for _ in range(12):r.reserve_model_call('test')
    with pytest.raises(Conflict):r.reserve_model_call('test')
def test_managed_dependency_plan(data):
    s,p,c=data;r=ToolRegistry(s)
    plan=Plan.model_validate({'steps':[{'id':'sale','tool':'prepare_sale','args':{'customer_id':{'ref':'customer.matches.0.id'},'items':[{'product_id':{'ref':'product.matches.0.id'},'quantity':2000}],'cash_paise':10000},'depends_on':['customer','product']},{'id':'product','tool':'search_products','args':{'query':'Rice'}},{'id':'customer','tool':'search_customers','args':{'query':'Ravi'}}]})
    result=execute_plan(r,plan)
    assert result['results'][-1]['result']['preview']['total']==12000
    assert 'confirmation_token' not in json.dumps(result)
    assert not s.snapshot()['sales']
def test_plan_rejects_invalid_and_ambiguous(data):
    s,p,c=data
    r=ToolRegistry(s)
    for raw in [
        {'steps':[{'id':'a','tool':'commit','args':{}}]},
        {'steps':[{'id':'a','tool':'get_summary','depends_on':['b']},{'id':'b','tool':'get_summary','depends_on':['a']}]},
        {'steps':[{'id':'a','tool':'get_summary','args':{'x':{'ref':'missing.x'}}}]},
        {'steps':[{'id':'a','tool':'prepare_restock'},{'id':'b','tool':'prepare_repayment'}]}]:
        with pytest.raises(Conflict):execute_plan(r,Plan.model_validate(raw))
    assert not r.trace
    s.add_product('Rice bran','g',1000,100,1)
    # "ri" is ambiguous and cannot feed a financial proposal.
    plan=Plan.model_validate({'steps':[{'id':'a','tool':'search_products','args':{'query':'ri'}},{'id':'b','tool':'prepare_restock','args':{'product_id':{'ref':'a.matches.0.id'},'quantity':100},'depends_on':['a']}]})
    with pytest.raises(Conflict):execute_plan(r,plan)
    assert not r.draft
def test_context_and_insights(data):
    s,p,c=data;r=ToolRegistry(s);r.invoke('get_customer',{'customer_id':c['id']});r.finish()
    assert s.load_agent_context()['last_customer_id']==c['id']
    s.clear_agent_context();assert s.load_agent_context()=={}
    r=ToolRegistry(s,read_only=True);assert r.invoke('get_cash_position',{})['recorded_cash_inflow']==0
    assert r.invoke('get_usual_items',{'customer_id':c['id']})['suggestions']==[]
    assert r.invoke('review_invoice_lines',{'lines':[{'name':'Rice'}]})['lines'][0]['catalogue']['matches'][0]['id']==p['id']
    r.finish();assert not s.load_agent_context()
    s.save_briefing({'reply':'test only'});assert s.latest_briefing()['reply']=='test only'
def test_image_boundary():
    with pytest.raises(Conflict):decode_image('abc','image/jpeg')
    with pytest.raises(Conflict):decode_image(base64.b64encode(b'invalid').decode(),'image/png')
    with pytest.raises(Conflict):decode_image(base64.b64encode(b'%PDF').decode(),'application/pdf')

def test_progress_only_observed_metadata(data):
    s,p,c=data;events=[];r=ToolRegistry(s,progress=events.append)
    r.reserve_model_call('inventory_agent')
    r.invoke('prepare_restock',{'product_id':p['id'],'quantity':12})
    assert events[0]=={'agent':'inventory_agent','status':'running'}
    assert events[1]['tool']=='prepare_restock' and events[1]['status']=='ok'
    assert set(events[1])=={'step','agent','tool','status','elapsed_ms'}
    assert r.draft['confirmation_token'] not in json.dumps(events)
    assert s.snapshot()['products'][0]['stock']==5000
