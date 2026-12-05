"""Dependency boundaries and baseline-relative Python decision-count checks.

This is an explicit AST proxy for complexity, not a claim of full cyclomatic analysis.
"""
import argparse
import ast
import json
from pathlib import Path

LIMIT=20
CORE_MODULES={'app/core.py','app/local_sync.py','app/local_totals.py'}
FORBIDDEN=('hisaab_agent','google','firebase_admin','fastapi','httpx','uvicorn','requests')


def decision_count(node):
    score=1
    def visit(n):
        nonlocal score
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda)):
            return
        if isinstance(n,(ast.If,ast.IfExp,ast.For,ast.AsyncFor,ast.While,ast.ExceptHandler,ast.comprehension)):
            score+=1
        if isinstance(n,ast.BoolOp):score+=len(n.values)-1
        if isinstance(n,ast.comprehension):score+=len(n.ifs)
        if isinstance(n,ast.Match):score+=len(n.cases)
        for child in ast.iter_child_nodes(n):visit(child)
    for item in node.body:visit(item)
    return score


def scan(root):
    scores={}
    violations=[]
    for directory in ('app','hisaab_agent'):
        for path in sorted((root/directory).rglob('*.py')):
            rel=path.relative_to(root).as_posix()
            tree=ast.parse(path.read_text(encoding='utf-8'),filename=rel)
            def walk(node,prefix=''):
                if isinstance(node,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
                    prefix=prefix+node.name+'.'
                    if not isinstance(node,ast.ClassDef):
                        key=rel+':'+prefix[:-1]
                        scores[key]=max(scores.get(key,0),decision_count(node))
                for child in ast.iter_child_nodes(node):walk(child,prefix)
            walk(tree)
            if rel in CORE_MODULES:
                for node in ast.walk(tree):
                    imports=[]
                    if isinstance(node,ast.Import):imports=[n.name for n in node.names]
                    elif isinstance(node,ast.ImportFrom) and node.module:imports=[node.module]
                    for imported in imports:
                        if imported.split('.')[0] in FORBIDDEN:
                            violations.append(f'{rel}:{node.lineno} forbidden dependency {imported}')
    return scores,violations


def compare(baseline,candidate):
    return sorted(f'{key}: {baseline.get(key,0)} -> {score}'
                  for key,score in candidate.items()
                  if score>max(LIMIT,baseline.get(key,0)))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',type=Path,required=True)
    p.add_argument('--candidate',type=Path,default=Path('.'))
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    baseline,_=scan(a.base)
    candidate,boundaries=scan(a.candidate)
    complexity=compare(baseline,candidate)
    report={'limit_for_new_functions':LIMIT,'baseline_functions':len(baseline),
            'candidate_functions':len(candidate),'baseline_max':max(baseline.values(),default=0),
            'candidate_max':max(candidate.values(),default=0),'dependency_violations':boundaries,
            'complexity_regressions':complexity,'passed':not (boundaries or complexity)}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,indent=2))
    print(json.dumps(report),flush=True)
    if not report['passed']:raise SystemExit(1)


if __name__=='__main__':main()
