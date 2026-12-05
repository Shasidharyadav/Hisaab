"""Privacy-safe API, agent and database telemetry. No content capture."""
import contextvars,functools,inspect,json,logging,math,os,re,sys,time,uuid
from contextlib import contextmanager
from collections import Counter
_request_id=contextvars.ContextVar('request_id',default=None)
_tracer=None
_provider=None
LOG=logging.getLogger('hisaab.telemetry')
LOG.setLevel(logging.INFO)
LOG.propagate=False
if not LOG.handlers:
    handler=logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter('%(message)s'))
    LOG.addHandler(handler)
_CODES=re.compile(r'^[a-zA-Z0-9_./{}:-]{1,120}$',re.ASCII)
_EVENTS={'http_request','ws_session','agent_workflow','agent_tool','database','provider','approval','client_event','startup','shutdown','admin'}
_STATUS={'ok','error','cancelled','rejected','timeout','aborted','complete','unavailable'}
_CHANNELS={'voice','text','briefing','scheduled','document','evaluation','mobile','managed','unknown'}
def code(value,default='unknown'):
    return value if isinstance(value,str) and _CODES.fullmatch(value) else default
def number(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) and 0<=v<=10**12
def configure():
    global _tracer,_provider
    if os.getenv('HISAAB_OBSERVABILITY_TRACE')!='1' or _provider is not None:return
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.sampling import ParentBased,TraceIdRatioBased
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter
    rate=float(os.getenv('HISAAB_TRACE_SAMPLE_RATE','0.05'))
    if not 0<=rate<=1:raise RuntimeError('Invalid trace sampling rate')
    provider=TracerProvider(resource=Resource.create({'service.name':'hisaab','service.version':code(os.getenv('K_REVISION','local'))}),sampler=ParentBased(TraceIdRatioBased(rate)))
    provider.add_span_processor(BatchSpanProcessor(CloudTraceSpanExporter(project_id=os.environ['GOOGLE_CLOUD_PROJECT']),max_queue_size=1024,max_export_batch_size=128,schedule_delay_millis=5000,export_timeout_millis=10000))
    _provider=provider;_tracer=provider.get_tracer('hisaab.instrumentation')
def shutdown():
    global _provider,_tracer
    provider=_provider;_provider=None;_tracer=None
    if provider is not None:provider.shutdown()
def emit(event,*,status='ok',elapsed_ms=None,operation=None,channel=None,status_code=None,method=None,**metrics):
    if event not in _EVENTS:return
    try:
        entry={'severity':'ERROR' if status=='error' else 'WARNING' if status in ('timeout','aborted') else 'INFO','message':'Hisaab '+event,'component':'hisaab','schema_version':1,'event':event,'status':status if status in _STATUS else 'error'}
        rid=_request_id.get()
        if rid:entry['request_id']=rid
        if operation is not None:entry['operation']=code(operation)
        if channel is not None:entry['channel']=channel if channel in _CHANNELS else 'unknown'
        if method in {'GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS','WS'}:entry['method']=method
        # Admin audit: opaque Firebase uids only (never email or other PII).
        for key in ('actor','subject'):
            if key in metrics:entry[key]=code(metrics[key])
        if number(status_code):entry['status_code']=int(status_code)
        if number(elapsed_ms):entry['elapsed_ms']=round(elapsed_ms,2)
        for key in ('input_tokens','output_tokens','total_tokens','model_calls','distinct_agents','tool_calls',
                    'audio_seconds','first_audio_ms','first_draft_ms','draft_count','close_code','client_duration_ms',
                    'turn_index','server_end_to_first_tool_ms','server_context_load_ms','server_tool_work_ms','server_end_to_preview_ms',
                    'server_draft_ready_to_turn_complete_ms','server_turn_complete_to_draft_ms',
                    'catalogue_index_lookups','catalogue_cache_hits'):
            if number(metrics.get(key)):entry[key]=round(metrics[key],2)
        if _tracer is not None:
            from opentelemetry.trace import get_current_span
            ctx=get_current_span().get_span_context()
            if ctx.is_valid:
                entry['logging.googleapis.com/trace']='projects/'+os.environ['GOOGLE_CLOUD_PROJECT']+'/traces/'+format(ctx.trace_id,'032x')
                entry['logging.googleapis.com/spanId']=format(ctx.span_id,'016x')
                entry['logging.googleapis.com/trace_sampled']=ctx.trace_flags.sampled
        LOG.info(json.dumps(entry,separators=(',',':'),allow_nan=False))
    except Exception:pass
@contextmanager
def span(operation):
    if _tracer is None:
        yield None;return
    from opentelemetry.trace import Status,StatusCode
    with _tracer.start_as_current_span(code(operation),record_exception=False,set_status_on_exception=False) as s:
        try:yield s
        except BaseException:
            s.set_status(Status(StatusCode.ERROR))
            raise
def classify(exc):
    import asyncio
    from app.core import Conflict
    if isinstance(exc,Conflict):return 'rejected'
    if isinstance(exc,asyncio.CancelledError):return 'cancelled'
    if isinstance(exc,TimeoutError):return 'timeout'
    return 'error'
def observed(event,operation):
    def wrap(fn):
        def report(start,status):
            emit(event,status=status,operation=operation,elapsed_ms=(time.perf_counter()-start)*1000)
        if inspect.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def run(*args,**kwargs):
                start=time.perf_counter()
                with span(operation):
                    try:result=await fn(*args,**kwargs)
                    except BaseException as e:report(start,classify(e));raise
                    report(start,'ok');return result
            return run
        @functools.wraps(fn)
        def run(*args,**kwargs):
            start=time.perf_counter()
            with span(operation):
                try:result=fn(*args,**kwargs)
                except BaseException as e:report(start,classify(e));raise
                report(start,'ok');return result
        return run
    return wrap
class ObservabilityMiddleware:
    """Pure ASGI instrumentation: stream duration, WebSocket lifetime and route templates."""
    def __init__(self,app):self.app=app
    async def __call__(self,scope,receive,send):
        if scope['type'] not in ('http','websocket'):return await self.app(scope,receive,send)
        if scope['type']=='http' and not scope.get('path','').startswith('/api/'):return await self.app(scope,receive,send)
        start=time.perf_counter();rid=uuid.uuid4().hex;token=_request_id.set(rid)
        scope.setdefault('state',{})['request_id']=rid
        status=500;close_code=None;accepted=False;failure=None
        ws=scope['type']=='websocket'
        async def wrapped_send(message):
            nonlocal status,close_code,accepted
            if message['type']=='http.response.start':
                status=message['status'];message=dict(message)
                message['headers']=[(k,v) for k,v in message.get('headers',[]) if k.lower()!=b'x-request-id']+[(b'x-request-id',rid.encode())]
            elif message['type']=='websocket.accept':accepted=True
            elif message['type']=='websocket.close':close_code=message.get('code',1000)
            await send(message)
        async def wrapped_receive():
            nonlocal close_code
            message=await receive()
            if message['type']=='websocket.disconnect':close_code=message.get('code',1000)
            return message
        try:
            with span('websocket' if ws else 'http_request') as s:
                try:await self.app(scope,wrapped_receive,wrapped_send)
                except BaseException as e:failure=classify(e);raise
                finally:
                    op=code(getattr(scope.get('route'),'path',None),'unmatched')
                    if ws:outcome=failure or ('rejected' if not accepted else 'error' if close_code not in (None,1000,1001) else 'ok')
                    else:outcome=failure or ('error' if status>=500 else 'rejected' if status>=400 else 'ok')
                    if s is not None:
                        s.update_name(('WS' if ws else code(scope.get('method')))+' '+op)
                        s.set_attribute('hisaab.operation',op)
                        if not ws:s.set_attribute('http.response.status_code',status)
                        if outcome=='error':
                            from opentelemetry.trace import Status,StatusCode
                            s.set_status(Status(StatusCode.ERROR))
                    emit('ws_session' if ws else 'http_request',status=outcome,operation=op,method='WS' if ws else scope.get('method'),status_code=None if ws else status,close_code=close_code,elapsed_ms=(time.perf_counter()-start)*1000)
        finally:_request_id.reset(token)
def model_usage(events):
    totals=Counter()
    for row in events if isinstance(events,list) else []:
        if not isinstance(row,dict):continue
        for src,dest in [('prompt_token_count','input_tokens'),('candidates_token_count','output_tokens'),('total_token_count','total_tokens')]:
            value=row.get(src)
            if number(value):totals[dest]+=value
    return dict(totals)
def distribution(values):
    vals=sorted(v for v in values if number(v))
    if not vals:return {'samples':0,'p50_ms':None,'p95_ms':None,'p99_ms':None}
    return {'samples':len(vals),**{f'p{int(p*100)}_ms':round(vals[max(0,math.ceil(len(vals)*p)-1)],2) for p in (.5,.95,.99)}}
def shop_diagnostics(telemetry,workflows):
    stages = [
        ('adk_command', 'elapsed_ms', 'typed_and_agent'),
        ('gemini_live_turn', 'server_end_to_first_audio_ms', 'voice_first_audio'),
        ('gemini_live_turn', 'server_end_to_first_tool_ms', 'voice_first_tool'),
        ('gemini_live_turn', 'server_context_load_ms', 'voice_context_load'),
        ('gemini_live_turn', 'server_tool_work_ms', 'voice_tool_work'),
        ('gemini_live_turn', 'server_end_to_preview_ms', 'voice_preview'),
        ('gemini_live_turn', 'server_draft_ready_to_turn_complete_ms', 'voice_draft_wait'),
        ('gemini_live_turn', 'server_turn_complete_to_draft_ms', 'voice_draft_send'),
        ('gemini_live_turn', 'server_end_to_draft_ms', 'voice_draft'),
        ('chirp3', 'elapsed_ms', 'speech_fallback'),
        ('cloud_tts', 'elapsed_ms', 'speech_synthesis'),
    ]
    groups = {label: distribution([r.get(field) for r in telemetry if r.get('kind') == kind])
              for kind, field, label in stages}
    done=sum(w.get('status')=='completed' for w in workflows)
    steps=[s for w in workflows for s in w.get('steps',[]) if isinstance(s,dict)]
    usage=Counter()
    for row in telemetry:
        if row.get('kind')=='adk_command':usage.update(model_usage(row.get('provider_usage_events',[])))
    return {'scope':'authenticated_shop','sample_limits':{'telemetry':100,'workflows':50},'telemetry_samples':len(telemetry),'workflows':{'samples':len(workflows),'completed':done,'not_completed':len(workflows)-done,'completion_rate':done/len(workflows) if workflows else None},'tools':{'samples':len(steps),'errors':sum(s.get('status')!='ok' for s in steps),'latency':distribution([s.get('elapsed_ms') for s in steps])},'latency':groups,'reported_adk_token_counts':dict(usage),'cost_per_transaction':None,'cost_status':'Requires reconciled billing and unique committed transaction denominator','scope_note':'Recent bounded samples, not fleet uptime or an SLO.'}

def record_telemetry_safely(store,payload):
    """Best-effort metrics never invalidate a completed business workflow."""
    try:store.record_telemetry(payload)
    except Exception:
        emit('database',operation='record_telemetry',status='error')
