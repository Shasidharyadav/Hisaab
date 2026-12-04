import base64
import pytest
from app.core import Conflict,Store
from hisaab_agent.cloud_services import pcm16,enabled
from app.notifications import token_key
from scripts.evaluate_cloud import words,distance,aggregate

def test_pcm_limits():
    assert pcm16(base64.b64encode(b'\0'*3200).decode())==b'\0'*3200
    for raw in (b'',b'x'*3201,b'x'*960002):
        with pytest.raises(Conflict):pcm16(base64.b64encode(raw).decode())
    with pytest.raises(Conflict):pcm16('!')

def test_disabled_by_default(monkeypatch):
    monkeypatch.setenv('GOOGLE_CLOUD_PROJECT','test')
    monkeypatch.delenv('HISAAB_SPEECH_ENABLED',raising=False)
    assert not enabled('SPEECH')
    monkeypatch.setenv('HISAAB_SPEECH_ENABLED','1')
    assert enabled('SPEECH')
    monkeypatch.delenv('GOOGLE_CLOUD_PROJECT')
    assert not enabled('SPEECH')

def test_notification_token_hash():
    token='test-token-12345678901234567890'
    assert len(token_key(token))==64 and token_key(token)!=token
    with pytest.raises(Conflict):token_key('invalid/token')

def test_eval_normalization_and_stats():
    assert words('రెండు కిలోలు!')==['రెండు','కిలోలు']
    assert distance(['one','two'],['one','three'])==1
    report=aggregate([{'passed':True,'elapsed_ms':100,'reference_words':2,'word_errors':1},{'passed':False,'elapsed_ms':300,'unauthorized_mutation':True}])
    assert report['p50_ms']==200 and report['p95_ms']==300 and report['wer']==.5 and report['unauthorized_mutations']==1

def test_semantic_suggestion_cannot_prepare_in_same_workflow(tmp_path):
    from hisaab_agent.tools import ToolRegistry
    store=Store(tmp_path/'qa.sqlite')
    p=store.add_product('QA rice','g',6000,5000,1000)
    registry=ToolRegistry(store)
    registry.unconfirmed_suggestions.add(p['id'])
    before=store.snapshot()
    assert 'error' in registry.invoke('prepare_sale',{'customer_id':'','items':[{'product_id':p['id'],'quantity':1000}]})
    assert 'error' in registry.invoke('prepare_restock',{'product_id':p['id'],'quantity':1000})
    assert registry.draft is None and store.snapshot()==before
