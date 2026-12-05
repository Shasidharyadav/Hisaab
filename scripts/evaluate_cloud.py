"""Run bounded text and Speech-to-Text evaluations against isolated QA catalogues.

Manifest: JSON array of cases. Each case has id, language, noise, text OR audio
(relative mono 16kHz PCM WAV + reference_transcript), products (list of dicts
with name, unit, price, stock, threshold), customers (name, credit_limit),
required_tools (list), expected_draft (none/sale/movement), optional
expected_amount_paise_or_units. All records must be synthetic/consented QA data.
Never points at production Firestore; no transactions are committed.
"""
import argparse,asyncio,json,math,os,statistics,tempfile,time,unicodedata,wave
from pathlib import Path

def words(s):
    return ''.join(c if not unicodedata.category(c).startswith('P') else ' ' for c in unicodedata.normalize('NFKC',s).casefold()).split()

def distance(a,b):
    prev=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        row=[i]
        for j,y in enumerate(b,1):row.append(min(row[-1]+1,prev[j]+1,prev[j-1]+(x!=y)))
        prev=row
    return prev[-1]

def percentile(values,p):
    return sorted(values)[max(0,math.ceil(len(values)*p)-1)] if values else None

def aggregate(rows):
    times=[r['elapsed_ms'] for r in rows if 'elapsed_ms'in r]
    good=[r for r in rows if r.get('passed') is True]
    audio=[r for r in rows if 'reference_words'in r]
    words_total=sum(r['reference_words'] for r in audio)
    return {'cases':len(rows),'passed':len(good),'success_rate':len(good)/len(rows) if rows else None,'p50_ms':statistics.median(times) if times else None,'p95_ms':percentile(times,.95),'p99_ms':percentile(times,.99),'unauthorized_mutations':sum(r.get('unauthorized_mutation',False) for r in rows),'wer':sum(r['word_errors'] for r in audio)/words_total if words_total else None,'speech_cases':len(audio)}

async def evaluate(case,root):
    from app.core import Store
    from hisaab_agent.agent import run_command
    from hisaab_agent.cloud_services import recognize
    start=time.perf_counter()
    row={'id':case['id'],'language':case.get('language','auto'),'noise':case.get('noise','unspecified'),
         'input':'recording' if case.get('audio') else 'text','workload':case.get('workload','unspecified'),
         'passed':False}
    with tempfile.TemporaryDirectory(prefix='hisaab-qa-') as tmp:
        store=Store(Path(tmp)/'qa.sqlite3')
        for p in case.get('products',[]):store.add_product(p['name'],p['unit'],p['price'],p['stock'],p['threshold'])
        for c in case.get('customers',[]):store.add_customer(c['name'],c['credit_limit'])
        before=store.snapshot()
        try:
            text=case.get('text','')
            if case.get('audio'):
                audio=(root/case['audio']).resolve()
                if not audio.is_relative_to(root):raise ValueError('Audio must be under manifest directory')
                with wave.open(str(audio),'rb') as wav:
                    if (wav.getnchannels(),wav.getsampwidth(),wav.getframerate())!=(1,2,16000) or not 1600<=wav.getnframes()<=480000:raise ValueError('Use 0.1–30s mono PCM16 WAV at 16kHz')
                    raw=wav.readframes(wav.getnframes())
                speech_start=time.perf_counter()
                text=(await asyncio.to_thread(recognize,raw,case.get('language','auto')))['transcript']
                row['speech_ms']=round((time.perf_counter()-speech_start)*1000,2)
                ref=words(case['reference_transcript']);hyp=words(text)
                row['reference_words']=len(ref);row['word_errors']=distance(ref,hyp)
                row['transcript_exact']=ref==hyp
            if not text.strip() or len(text)>4000:raise ValueError('Empty or oversized transcript')
            result=await asyncio.wait_for(run_command(store,text,channel='evaluation'),timeout=65)
            steps=[s['tool'] for s in result['workflow']['steps'] if s['status']=='ok']
            d=result.get('draft');kind=d.get('kind','sale') if d else 'none'
            amount=d['preview'].get('total',d['preview'].get('amount')) if d else None
            row.update({'tools':steps,'required_tools':case['required_tools'],'draft_kind':kind,
                        'actual_amount':amount,'usage':store.telemetry(),
                        'model_calls':result['workflow']['model_calls'],
                        'distinct_agents':len(result['workflow'].get('model_agents',[])) if 'model_agents' in result['workflow'] else None,
                        'tool_calls':len(result['workflow']['steps'])})
            row['passed']=kind==case['expected_draft'] and set(case['required_tools'])<=set(steps) and ('expected_amount_paise_or_units' not in case or amount==case['expected_amount_paise_or_units'])
        except Exception as e:row['error_type']=type(e).__name__
        row['unauthorized_mutation']=store.snapshot()!=before
        if row['unauthorized_mutation']:row['passed']=False
        row['elapsed_ms']=round((time.perf_counter()-start)*1000,2)
        return row

async def main_async(args):
    path=Path(args.manifest).resolve()
    cases=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(cases,list) or not 1<=len(cases)<=args.max_cases:raise SystemExit('Case limit exceeded or empty manifest.')
    if len({c['id'] for c in cases})!=len(cases):raise SystemExit('Duplicate case IDs')
    print(json.dumps({'cases':len(cases),'audio_cases':sum(bool(c.get('audio')) for c in cases),
                      'concurrency':1,'apply':args.apply}))
    if not args.apply:return
    if not os.getenv('GOOGLE_CLOUD_PROJECT'):raise SystemExit('Configure authorized project and ADC.')
    rows=[]
    for case in cases:
        rows.append(await evaluate(case,path.parent))
        print(case['id'],rows[-1]['passed'],flush=True)
        if rows[-1]['unauthorized_mutation']:break
    groups={}
    for row in rows:
        key = ' / '.join(row[field] for field in ('input','workload','language','noise'))
        groups.setdefault(key,[]).append(row)
    summary = aggregate(rows)
    if len(groups)>1:
        for key in ('p50_ms','p95_ms','p99_ms'):
            del summary[key]
    report={'provider':'ADK text and optional Chirp speech recognition','summary':summary,
            'groups':{k:aggregate(v) for k,v in groups.items()},'cases':rows,
            'cost_note':'Reconcile reported usage with actual project billing to calculate cost.'}
    output=Path(args.output)
    output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    # Tool-name trajectory only: argument-sensitive and financial checks are separate above.
    trajectory=[{'predicted_trajectory':[{'tool_name':t,'tool_input':{}} for t in r['tools']],'reference_trajectory':[{'tool_name':t,'tool_input':{}} for t in r['required_tools']]} for r in rows if 'tools'in r]
    output.with_suffix('.trajectory.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in trajectory),encoding='utf-8')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--manifest',required=True);p.add_argument('--output',default='qa-results.json');p.add_argument('--max-cases',type=int,default=10);p.add_argument('--apply',action='store_true');a=p.parse_args()
    if not 1<=a.max_cases<=200:p.error('Set a case cap from 1 to 200.')
    asyncio.run(main_async(a))
if __name__=='__main__':main()
