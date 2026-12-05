"""Baseline-relative OpenAPI compatibility guard for existing HTTP routes.

Checks operation removal, input parameter/field requirements, existing field
types/references, response codes and media types. Not semantic compatibility
or a replacement for integration tests.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

METHODS={'get','put','post','delete','patch','options','head','trace'}
CONSTRAINTS={'type','format','$ref','enum','const','minimum','maximum',
             'exclusiveMinimum','exclusiveMaximum','minLength','maxLength',
             'pattern','minItems','maxItems','nullable','additionalProperties'}


def schema_issues(old,new,path,*,input_schema):
    issues=[]
    if not isinstance(old,dict) or not isinstance(new,dict):
        return [] if old==new else [path+': schema changed']
    for key in CONSTRAINTS:
        if key in old and old[key]!=new.get(key):
            issues.append(f'{path}: changed {key}')
        elif input_schema and key not in old and key in new:
            issues.append(f'{path}: added constraint {key}')
    old_required=set(old.get('required',[]));new_required=set(new.get('required',[]))
    if input_schema and new_required-old_required:
        issues.append(f'{path}: new required fields {sorted(new_required-old_required)}')
    if not input_schema and old_required-new_required:
        issues.append(f'{path}: removed response requirements {sorted(old_required-new_required)}')
    for name,field in old.get('properties',{}).items():
        if name not in new.get('properties',{}):
            issues.append(f'{path}: removed property {name}')
        else:
            issues.extend(schema_issues(field,new['properties'][name],path+'.'+name,input_schema=input_schema))
    for key in ('items','anyOf','oneOf','allOf'):
        if key not in old:continue
        if key not in new:
            issues.append(f'{path}: removed {key}')
        elif key=='items':
            issues.extend(schema_issues(old[key],new[key],path+'.items',input_schema=input_schema))
        elif old[key]!=new[key]:
            issues.append(f'{path}: changed {key}')
    return issues


def media_issues(old,new,path,*,input_schema):
    issues=[]
    for media,content in old.items():
        if media not in new:
            issues.append(f'{path}: removed media type {media}')
        else:
            issues.extend(schema_issues(content.get('schema',{}),new[media].get('schema',{}),
                                       f'{path} {media}',input_schema=input_schema))
    return issues


def operation_issues(old,new,path):
    issues=[]
    params=lambda op:{(p['in'],p['name']):p for p in op.get('parameters',[])}
    before,after=params(old),params(new)
    for key,p in before.items():
        if key not in after:
            issues.append(f'{path}: removed parameter {key}')
            continue
        q=after[key]
        if q.get('required',False) and not p.get('required',False):
            issues.append(f'{path}: parameter now required {key}')
        issues.extend(schema_issues(p.get('schema',{}),q.get('schema',{}),f'{path} {key}',input_schema=True))
    for key in after.keys()-before.keys():
        if after[key].get('required',False):issues.append(f'{path}: new required parameter {key}')
    ob,nb=old.get('requestBody',{}),new.get('requestBody',{})
    if nb.get('required',False) and not ob.get('required',False):
        issues.append(f'{path}: request body now required')
    issues.extend(media_issues(ob.get('content',{}),nb.get('content',{}),path+' request',input_schema=True))
    for code,response in old.get('responses',{}).items():
        if code not in new.get('responses',{}):
            issues.append(f'{path}: removed response {code}')
        else:
            issues.extend(media_issues(response.get('content',{}),new['responses'][code].get('content',{}),
                                       f'{path} response {code}',input_schema=False))
    return issues


def compare(old,new):
    issues=[];count=0
    for path,item in old.get('paths',{}).items():
        for method,operation in item.items():
            if method not in METHODS:continue
            count+=1
            candidate=new.get('paths',{}).get(path,{}).get(method)
            label=f'{method.upper()} {path}'
            if candidate is None:issues.append(f'{label}: removed operation')
            else:issues.extend(operation_issues(operation,candidate,label))
    # Existing named components are conservatively treated as both request and
    # response shapes; new optional properties are allowed.
    old_components=old.get('components',{}).get('schemas',{})
    new_components=new.get('components',{}).get('schemas',{})
    for name,schema in old_components.items():
        if name not in new_components:issues.append(f'component {name}: removed')
        else:
            issues.extend(schema_issues(schema,new_components[name],name,input_schema=True))
            issues.extend(schema_issues(schema,new_components[name],name,input_schema=False))
    return {'baseline_operations':count,'baseline_components':len(old_components),
            'issues':sorted(set(issues)),'passed':not issues}


def schema(root,directory,label):
    env={k:v for k,v in os.environ.items() if not k.startswith(('GOOGLE_','GEMINI_','FIREBASE_','HISAAB_')) and k not in ('K_SERVICE','FIRESTORE_EMULATOR_HOST')}
    output=directory/(label+'.json')
    env.update(HISAAB_MODE='local',HISAAB_DB=str(directory/(label+'.sqlite3')),
               GOOGLE_GENAI_USE_VERTEXAI='false',GOOGLE_GENAI_USE_ENTERPRISE='false',
               PYTHONPATH=str(root.resolve()))
    code='import json,sys; from app.main import app; from pathlib import Path; Path(sys.argv[1]).write_text(json.dumps(app.openapi()),encoding="utf-8")'
    subprocess.run([sys.executable,'-c',code,str(output)],cwd=root,env=env,check=True,timeout=60)
    return json.loads(output.read_text(encoding='utf-8'))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',type=Path,required=True)
    p.add_argument('--candidate',type=Path,default=Path('.'))
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='hisaab-openapi-') as tmp:
        directory=Path(tmp)
        result=compare(schema(a.base,directory,'baseline'),schema(a.candidate,directory,'candidate'))
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2))
    print(json.dumps(result),flush=True)
    if not result['passed']:raise SystemExit(1)


if __name__=='__main__':main()
