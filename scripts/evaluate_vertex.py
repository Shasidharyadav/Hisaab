"""Optional Google Gen AI evaluation of exported tool-name trajectories.

Uses only QA tool names with empty tool_input, not private records.
Requires the optional Vertex evaluation SDK and explicit --apply.
"""
import argparse,json,os
from pathlib import Path
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dataset',required=True);p.add_argument('--output',default='vertex-trajectory-summary.json');p.add_argument('--apply',action='store_true');p.add_argument('--max-cases',type=int,default=20)
    a=p.parse_args()
    rows=[json.loads(line) for line in Path(a.dataset).read_text().splitlines() if line.strip()]
    if not 1<=len(rows)<=a.max_cases<=200:p.error('Case limit exceeded.')
    for row in rows:
        if set(row)!={'predicted_trajectory','reference_trajectory'}:p.error('Unexpected dataset fields.')
        if any(set(x)!={'tool_name','tool_input'} or x['tool_input']!={} or not isinstance(x['tool_name'],str) or len(x['tool_name'])>80 for seq in row.values() for x in seq):p.error('Only tool-name QA trajectories are accepted.')
    print('Trajectory cases:',len(rows),'apply:',a.apply)
    if not a.apply:return
    import pandas as pd
    import vertexai
    from vertexai.evaluation import EvalTask
    vertexai.init(project=os.environ['GOOGLE_CLOUD_PROJECT'],location=os.getenv('GOOGLE_CLOUD_LOCATION','us-central1'))
    result=EvalTask(dataset=pd.DataFrame(rows),metrics=['trajectory_exact_match','trajectory_any_order_match','trajectory_precision','trajectory_recall']).evaluate()
    Path(a.output).write_text(json.dumps(result.summary_metrics,default=str,indent=2),encoding='utf-8')
if __name__=='__main__':main()
