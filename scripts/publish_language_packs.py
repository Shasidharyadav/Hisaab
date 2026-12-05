"""Discover and publish Cloud Translation v3 language packs with an explicit spending bound.

Run from the repo root using ADC. No customer data or caller-provided text is accepted.
Dry run by default; discovery is read-only. Only --publish performs translations/writes.
"""
import argparse
import json
import os
from app.translations import discover,pack_ref,read_pack,source,translate_pack,version

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project',default=os.getenv('GOOGLE_CLOUD_PROJECT'))
    p.add_argument('--location',default='global')
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--list',action='store_true')
    group.add_argument('--languages',nargs='+')
    group.add_argument('--all',action='store_true')
    p.add_argument('--publish',action='store_true')
    p.add_argument('--max-characters',type=int,default=50000)
    p.add_argument('--glossaries-json',help='Optional JSON map from language code to full glossary resource name; glossary location must match --location.')
    a=p.parse_args()
    if not a.project or not 1<=a.max_characters<=5000000:p.error('Set project and a positive character cap <= 5,000,000.')
    if a.list and a.publish:p.error('--list cannot publish')
    from google.cloud import translate_v3,firestore
    parent=f'projects/{a.project}/locations/{a.location}'
    client=translate_v3.TranslationServiceClient()
    available=discover(client,parent)
    if a.list:
        print(json.dumps(available,ensure_ascii=False,indent=2));return
    codes=sorted(available) if a.all else sorted(set(a.languages))
    unknown=set(codes)-set(available)
    if unknown:p.error('Unsupported targets: '+', '.join(sorted(unknown)))
    db=firestore.Client(project=a.project)
    pending=[c for c in codes if read_pack(db,c) is None]
    chars=sum(map(len,source()))*len(pending)
    print(json.dumps({'version':version(),'targets':pending,'cached':len(codes)-len(pending),'source_characters':chars,'publish':a.publish},ensure_ascii=False))
    if not a.publish:return
    if chars>a.max_characters:p.error('Character cap exceeded; no translation calls made.')
    glossaries={}
    if a.glossaries_json:
        with open(a.glossaries_json,encoding='utf-8') as f:glossaries=json.load(f)
        if not isinstance(glossaries,dict) or any(c not in available or not isinstance(v,str) or not v.startswith(parent+'/glossaries/') for c,v in glossaries.items()):p.error('Invalid glossary configuration.')
    # Sequential generation: run a single publisher at a time. Existing versioned packs are immutable.
    for code in pending:
        if read_pack(db,code) is not None:continue
        pack=translate_pack(client,parent,code,available[code],glossaries.get(code))
        pack_ref(db,code).create(pack)
        print('Published',code,flush=True)
if __name__=='__main__':main()
