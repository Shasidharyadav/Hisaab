"""Bounded dependency-plan executor for the optional managed ADK planner.

The remote planner cannot read Firestore or execute tools itself. It returns an
untrusted plan. The authenticated gateway validates and executes allowed steps.
"""
import json,re
from pydantic import BaseModel,Field,ConfigDict,ValidationError
from app.core import Conflict

class Step(BaseModel):
    model_config=ConfigDict(extra='forbid')
    id:str=Field(pattern=r'^[a-z][a-z0-9_]{0,31}$')
    tool:str=Field(pattern=r'^[a-z][a-z0-9_]{0,63}$')
    args:dict=Field(default_factory=dict,max_length=12)
    depends_on:list[str]=Field(default_factory=list,max_length=8)
class Plan(BaseModel):
    model_config=ConfigDict(extra='forbid')
    steps:list[Step]=Field(max_length=8)
    clarification:str|None=Field(default=None,max_length=600)

def parse_plan(text):
    if len(text)>16000:raise Conflict('Plan too large.')
    raw=text.strip()
    if raw.startswith('```json') and raw.endswith('```'):raw=raw[7:-3].strip()
    try:return Plan.model_validate_json(raw)
    except ValidationError as e:raise Conflict('Managed planner returned an invalid plan.') from e

def execute_plan(registry,plan):
    """Validate graph, then execute in dependency order; stop on any tool error."""
    steps={s.id:s for s in plan.steps}
    if len(steps)!=len(plan.steps):raise Conflict('Duplicate step ID.')
    if plan.clarification and steps:raise Conflict('Clarification cannot contain executable steps.')
    if not steps:return {'clarification':plan.clarification or 'Please clarify the request.','results':[]}
    writes=[s for s in plan.steps if s.tool.startswith('prepare_')]
    if len(writes)>1 or (registry.read_only and writes):raise Conflict('At most one reviewable proposal is permitted.')
    ordered=[];visiting=set();done=set()
    def visit(s):
        if s.id in visiting:raise Conflict('Cyclic workflow.')
        if s.id in done:return
        if s.tool not in registry.functions:raise Conflict('Tool not permitted.')
        visiting.add(s.id)
        for d in s.depends_on:
            if d not in steps:raise Conflict('Unknown dependency.')
            visit(steps[d])
        visiting.remove(s.id);done.add(s.id);ordered.append(s)
    for s in plan.steps:visit(s)
    if writes and ordered[-1].id!=writes[0].id:raise Conflict('A proposal must be the final step.')
    results={}
    def resolve(v,allowed):
        if isinstance(v,dict):
            if 'ref' in v:
                if set(v)!={'ref'} or not isinstance(v['ref'],str):raise Conflict('Invalid reference.')
                bits=v['ref'].split('.')
                if len(bits)<2 or bits[0] not in allowed or bits[0] not in results:raise Conflict('Unresolved or undeclared dependency.')
                root=results[bits[0]]
                if root.get('ambiguous'):raise Conflict('Ambiguous match; ask the owner to clarify.')
                obj=root
                for bit in bits[1:]:
                    if isinstance(obj,dict) and bit in obj:obj=obj[bit]
                    elif isinstance(obj,list) and bit.isdigit() and int(bit)<len(obj):obj=obj[int(bit)]
                    else:raise Conflict('Invalid result reference.')
                return obj
            return {k:resolve(x,allowed) for k,x in v.items()}
        if isinstance(v,list):return [resolve(x,allowed) for x in v]
        return v
    # Preflight references and graph permissions before any tool runs.
    def refs(v):
        if isinstance(v,dict):
            if 'ref' in v:
                if set(v)!={'ref'} or not isinstance(v['ref'],str):raise Conflict('Invalid reference.')
                yield v['ref'].split('.')[0]
            else:
                for x in v.values():yield from refs(x)
        elif isinstance(v,list):
            for x in v:yield from refs(x)
    for s in ordered:
        if not set(refs(s.args)).issubset(s.depends_on):raise Conflict('Reference requires a declared dependency.')
    for s in ordered:
        result=registry.invoke(s.tool,resolve(s.args,set(s.depends_on)))
        if result.get('error'):raise Conflict(result['error'])
        results[s.id]=result
    return {'clarification':None,'results':[{'step':s.id,'tool':s.tool,'result':results[s.id]} for s in ordered]}

def planner_instruction(registry):
    import inspect
    spec=[]
    for key,(domain,fn) in registry.functions.items():
        if registry.read_only and key.startswith(('prepare_','add_')):continue
        spec.append(key+str(inspect.signature(fn))+' — '+(fn.__doc__ or ''))
    return """Return JSON only with {"steps":[{"id":"s1","tool":"allowed_tool","args":{},"depends_on":[]}],"clarification":null}.
Plan the owner's business request, not an execution or answer. Use up to eight
steps with exact argument names. Resolve names using search tools; refer to an
earlier result with {"ref":"s1.matches.0.id"} and declare s1 in depends_on.
Never fabricate identifiers or values; ask clarification when necessary. At most
one prepare_* step, only as the final step, and never claim a transaction was
committed. Do not plan unrelated actions. If clarification is necessary, return
empty steps and a short clarification in the user's language. Allowed tools:
"""+'\n'.join(spec)
