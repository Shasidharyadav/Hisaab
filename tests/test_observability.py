import json
import math
import pytest
from fastapi.testclient import TestClient
from app import main,observability as o
from app.core import Store,Conflict

def test_no_content_in_telemetry(monkeypatch):
    entries=[]
    monkeypatch.setattr(o.LOG,'info',lambda s:entries.append(json.loads(s)))
    o.emit('provider',operation='test',elapsed_ms=12.5,prompt='PRIVATE CUSTOMER',token='SECRET',input_tokens=3,output_tokens=float('nan'))
    assert entries[0]['input_tokens']==3
    assert 'output_tokens' not in entries[0]
    assert 'PRIVATE CUSTOMER' not in str(entries) and 'SECRET' not in str(entries)

def test_gateway_correlation_and_path_redaction(monkeypatch):
    entries=[]
    monkeypatch.setattr(o.LOG,'info',lambda s:entries.append(json.loads(s)))
    c=TestClient(main.app, base_url="http://localhost")
    res=c.get('/api/no-such-route/secret-record')
    assert res.status_code==404
    entry=next(x for x in entries if x['event']=='http_request')
    assert entry['request_id']==res.headers['X-Request-ID'] and 'secret-record' not in str(entry)
    assert entry['status_code']==404

def test_transaction_rejection_does_not_change_state(tmp_path,monkeypatch):
    entries=[]
    monkeypatch.setattr(o.LOG,'info',lambda s:entries.append(json.loads(s)))
    store=Store(tmp_path/'test.sqlite')
    before=store.snapshot()
    with pytest.raises(Conflict):store.commit('invalid',False,'SECRET')
    assert store.snapshot()==before
    assert any(x['event']=='approval' and x['status']=='rejected' for x in entries)
    assert 'SECRET' not in str(entries)

def test_diagnostics_separate_metrics_and_missing_cost():
    report=o.shop_diagnostics([{'kind':'gemini_live_turn','server_end_to_first_audio_ms':10,'server_end_to_draft_ms':90},{'kind':'adk_command','elapsed_ms':300,'provider_usage_events':[{'total_token_count':5}]}],[{'status':'completed','steps':[{'status':'error','elapsed_ms':3}]}])
    assert report['latency']['voice_first_audio']['p95_ms']==10
    assert report['latency']['voice_draft']['p95_ms']==90
    assert report['latency']['typed_and_agent']['p95_ms']==300
    assert report['tools']['errors']==1 and report['cost_per_transaction'] is None
    assert report['reported_adk_token_counts']['total_tokens']==5
    assert o.distribution([float('nan'),None])['samples']==0

def test_config_bounded_labels():
    from scripts.render_observability_config import render
    metrics,dashboard,_=render('hisaab')
    assert len(metrics)==10 and len(dashboard['gridLayout']['widgets'])==10
    assert all('labelExtractors' not in m for m in metrics)
    with pytest.raises(ValueError):render('bad" OR true')

def test_telemetry_failure_is_nonfatal(monkeypatch):
    entries=[]
    monkeypatch.setattr(o.LOG,'info',lambda s:entries.append(json.loads(s)))
    class Broken:
        def record_telemetry(self,payload):raise RuntimeError('private provider payload')
    o.record_telemetry_safely(Broken(),{'kind':'adk_command'})
    assert entries[-1]['operation']=='record_telemetry'
    assert entries[-1]['status']=='error'
    assert 'private provider payload' not in str(entries)
