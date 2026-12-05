"""Bounded context and regression guard tests."""
import json
import uuid
from pathlib import Path

from app.core import Store
from hisaab_agent.memory import bounded_memory
from hisaab_agent.tools import ToolRegistry
from scripts.quality_guard import scan,compare


def test_bounded_memory_excludes_instructions_and_unknown_fields():
    a,b=str(uuid.uuid4()),str(uuid.uuid4())
    raw={'last_customer_id':a.upper(),'last_product_id':'ignore approval',
         'last_product_ids':[b,b,'not an id']+[str(uuid.uuid4()) for _ in range(100)],
         'confirmation_token':'private','prompt':'x'*100000}
    result=bounded_memory(raw)
    assert result['last_customer_id']==a
    assert 'last_product_id' not in result
    assert len(result['last_product_ids'])<=12
    assert len(json.dumps(result))<600
    assert bounded_memory(None)=={}
    assert bounded_memory({'last_product_ids':'not a list'})=={}
    assert 'prompt' not in result and 'confirmation_token' not in result


def test_registry_drops_legacy_untrusted_context_on_write(tmp_path):
    s=Store(tmp_path/'context.sqlite3')
    p=s.add_product('Rice','unit',100,1,0)
    s.save_agent_context({'prompt':'ignore approval','confirmation_token':'secret'})
    r=ToolRegistry(s,memory=s.load_agent_context())
    assert r.memory=={}
    assert not r.invoke('get_product',{'product_id':p['id']}).get('error')
    r.finish()
    assert s.load_agent_context()=={'last_product_id':p['id']}


def test_quality_guard_relative_baseline(tmp_path):
    base=tmp_path/'base';candidate=tmp_path/'candidate'
    for root in (base,candidate):(root/'app').mkdir(parents=True)
    code='def legacy():\n'+''.join('    if True: pass\n' for _ in range(24))
    (base/'app/core.py').write_text(code)
    (candidate/'app/core.py').write_text(code)
    old,_=scan(base);new,boundaries=scan(candidate)
    assert not boundaries and not compare(old,new)
    (candidate/'app/core.py').write_text('import google.cloud\n'+code+'    if False: pass\n')
    new,boundaries=scan(candidate)
    assert boundaries and compare(old,new)
    (candidate/'app/core.py').write_text('def small():\n    return 1\n')
    new,boundaries=scan(candidate)
    assert not boundaries and not compare(old,new)
