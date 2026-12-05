from app.observability import observed,record_telemetry_safely
"""Optional, bounded Google providers. All results are advisory; no commits."""
import base64,binascii,os,re,time
from app.core import Conflict

def enabled(feature):
    return bool(os.getenv('GOOGLE_CLOUD_PROJECT')) and os.getenv('HISAAB_'+feature+'_ENABLED')=='1'

def pcm16(encoded):
    try:raw=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error):raise Conflict('Invalid audio.')
    if not 3200<=len(raw)<=16000*2*30 or len(raw)%2:raise Conflict('Record 0.1–30 seconds of mono PCM16 at 16 kHz.')
    return raw

@observed('provider','chirp3')
def recognize(raw,language='auto'):
    from google.cloud import speech_v2
    from google.cloud.speech_v2.types import cloud_speech as s
    if language!='auto' and not re.fullmatch(r'[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,2}',language):raise Conflict('Invalid language code.')
    location=os.getenv('HISAAB_SPEECH_LOCATION','us')
    project=os.environ['GOOGLE_CLOUD_PROJECT']
    client=speech_v2.SpeechClient(client_options={'api_endpoint':f'{location}-speech.googleapis.com'})
    try:
        response=client.recognize(request=s.RecognizeRequest(
            recognizer=f'projects/{project}/locations/{location}/recognizers/_',
            config=s.RecognitionConfig(model='chirp_3',language_codes=[language],
                explicit_decoding_config=s.ExplicitDecodingConfig(encoding=s.ExplicitDecodingConfig.AudioEncoding.LINEAR16,sample_rate_hertz=16000,audio_channel_count=1),
                features=s.RecognitionFeatures(enable_automatic_punctuation=True)),
            content=raw),timeout=30,retry=None)
        text=' '.join(r.alternatives[0].transcript for r in response.results if r.alternatives).strip()
        return {'transcript':text[:4000],'provider':'chirp_3','status':'review_transcript'}
    finally:client.transport.close()

@observed('provider','cloud_tts')
def speak(text,language):
    from google.cloud import texttospeech as t
    if not re.fullmatch(r'[a-z]{2,3}-[A-Z]{2}',language):raise Conflict('Choose a supported speech language.')
    # Do not select or claim a specific premium voice without provisioning.
    client=t.TextToSpeechClient()
    try:
        response=client.synthesize_speech(request=t.SynthesizeSpeechRequest(input=t.SynthesisInput(text=text),voice=t.VoiceSelectionParams(language_code=language),audio_config=t.AudioConfig(audio_encoding=t.AudioEncoding.MP3)),timeout=25,retry=None)
        return bytes(response.audio_content)
    finally:client.transport.close()

@observed('provider','document_ai')
def invoice_entities(raw,mime):
    from google.cloud import documentai
    name=os.environ['HISAAB_INVOICE_PROCESSOR']
    match=re.fullmatch(r'projects/[^/]+/locations/([a-z0-9-]+)/processors/[^/]+(?:/processorVersions/[^/]+)?',name)
    if not match:raise ValueError('Invalid processor resource')
    client=documentai.DocumentProcessorServiceClient(client_options={'api_endpoint':match[1]+'-documentai.googleapis.com'})
    try:
        result=client.process_document(request=documentai.ProcessRequest(name=name,raw_document=documentai.RawDocument(content=raw,mime_type=mime)),timeout=35,retry=None)
        def value(e,n=160):
            return (e.mention_text or '').strip()[:n] or None
        fields={};lines=[];uncertainties=[]
        for e in result.document.entities:
            if e.type_=='line_item' and len(lines)<30:
                p={x.type_.split('/')[-1]:x for x in e.properties}
                desc=p.get('description') or p.get('product_code')
                if desc is None or not value(desc,120):uncertainties.append('A line has no readable product description.');continue
                lines.append({'name':value(desc,120),'quantity':value(p['quantity'],40) if 'quantity' in p else None,'unit':value(p['unit'],30) if 'unit' in p else None,'amount':value(p['amount'],40) if 'amount' in p else None})
                if any(x.confidence<0.8 for x in e.properties):uncertainties.append('Check a low-confidence line item.')
            else:
                fields[e.type_]=value(e)
                if e.confidence<0.8:uncertainties.append('Check '+e.type_[:50])
        return {'supplier':fields.get('supplier_name'),'invoice_number':(fields.get('invoice_id') or '')[:80] or None,'date':(fields.get('invoice_date') or '')[:40] or None,'currency':(fields.get('currency') or '')[:12] or None,'total':(fields.get('total_amount') or '')[:40] or None,'lines':lines,'uncertainties':uncertainties[:30]}
    finally:client.transport.close()

@observed('provider','vision_ocr')
def vision_text(raw):
    from google.cloud import vision
    client=vision.ImageAnnotatorClient()
    try:
        result=client.document_text_detection(image=vision.Image(content=raw),timeout=20,retry=None)
        if result.error.message:raise RuntimeError('OCR failed')
        return (result.full_text_annotation.text or '')[:12000]
    finally:client.transport.close()

def measured(store,kind,start,status):
    # No transcripts, document contents or financial data in provider telemetry.
    record_telemetry_safely(store,{'kind':kind,'elapsed_ms':round((time.perf_counter()-start)*1000,2),'status':status})
