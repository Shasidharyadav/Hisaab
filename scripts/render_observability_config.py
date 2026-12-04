"""Render deployment-only Cloud Logging/Monitoring JSON. No API calls.
Review and provision explicitly; per-revision charts preserve series boundaries.
"""
import argparse,json,re
from pathlib import Path

def render(service):
    if not re.fullmatch(r'[a-z][a-z0-9-]{0,62}',service):raise ValueError('Invalid Cloud Run service')
    base=f'resource.type="cloud_run_revision" AND resource.labels.service_name="{service}" AND jsonPayload.component="hisaab"'
    def count(name,condition):
        return {'name':name,'description':name.replace('_',' '),'filter':base+' AND '+condition}
    def dist(name,condition,field):
        return {**count(name,condition+' AND jsonPayload.'+field+':*'),'metricDescriptor':{'metricKind':'DELTA','valueType':'DISTRIBUTION','unit':'ms'},'valueExtractor':'EXTRACT(jsonPayload.'+field+')','bucketOptions':{'explicitBuckets':{'bounds':[1,5,10,25,50,100,250,500,1000,2000,5000,10000,20000,60000,120000,300000]}}}
    metrics=[
      count('hisaab_http_requests','jsonPayload.event="http_request"'),
      count('hisaab_http_5xx','jsonPayload.event="http_request" AND jsonPayload.status_code>=500'),
      count('hisaab_tool_errors','jsonPayload.event="agent_tool" AND jsonPayload.status="error"'),
      count('hisaab_agent_failures','jsonPayload.event="agent_workflow" AND (jsonPayload.status="error" OR jsonPayload.status="timeout")'),
      count('hisaab_approval_rejections','jsonPayload.event="approval" AND jsonPayload.status="rejected"'),
      count('hisaab_provider_failures','jsonPayload.event="provider" AND jsonPayload.status="error"'),
      dist('hisaab_http_latency','jsonPayload.event="http_request"','elapsed_ms'),
      dist('hisaab_agent_latency','jsonPayload.event="agent_workflow"','elapsed_ms'),
      dist('hisaab_voice_first_audio','jsonPayload.operation="gemini_live_turn"','first_audio_ms'),
      dist('hisaab_voice_draft','jsonPayload.operation="gemini_live_turn"','first_draft_ms')]
    def filt(name):
        return f'metric.type="logging.googleapis.com/user/{name}" AND resource.type="cloud_run_revision" AND resource.labels.service_name="{service}"'
    def chart(name,title,dist=False):
        align=['ALIGN_PERCENTILE_50','ALIGN_PERCENTILE_95','ALIGN_PERCENTILE_99'] if dist else ['ALIGN_SUM']
        return {'title':title,'xyChart':{'dataSets':[{'timeSeriesQuery':{'timeSeriesFilter':{'filter':filt(name),'aggregation':{'alignmentPeriod':'600s','perSeriesAligner':a}}},'plotType':'LINE','legendTemplate':a.replace('ALIGN_','')} for a in align],'yAxis':{'label':'ms' if dist else 'count / 10 min','scale':'LINEAR'}}}
    dashboard={'displayName':'Hisaab production - '+service,'gridLayout':{'columns':'2','widgets':[chart(m['name'],m['description'],m.get('metricDescriptor') is not None) for m in metrics]}}
    return metrics,dashboard,filt

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--service',required=True);p.add_argument('--output',required=True);p.add_argument('--project',required=True)
    p.add_argument('--notification-channel',action='append',default=[])
    a=p.parse_args()
    if not re.fullmatch(r'[a-z][a-z0-9-]{4,62}',a.project):p.error('Invalid project ID')
    prefix=f'projects/{a.project}/notificationChannels/'
    if any(not c.startswith(prefix) or not c[len(prefix):].isdigit() for c in a.notification_channel):p.error('Notification channel must belong to this project.')
    metrics,dashboard,filt=render(a.service);out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
    def write(path,value):path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
    for m in metrics:write(out/(m['name']+'.json'),m)
    write(out/'dashboard.json',dashboard)
    # Initial low-volume pilot thresholds; tune against real traffic before paging.
    for metric,threshold,align in [('hisaab_http_5xx',5,'ALIGN_SUM'),('hisaab_agent_failures',3,'ALIGN_SUM'),('hisaab_provider_failures',3,'ALIGN_SUM'),('hisaab_http_latency',5000,'ALIGN_PERCENTILE_95')]:
        policy={'displayName':metric.replace('_',' '),'combiner':'OR','enabled':bool(a.notification_channel),'notificationChannels':a.notification_channel,'conditions':[{'displayName':'Pilot threshold per revision','conditionThreshold':{'filter':filt(metric),'aggregations':[{'alignmentPeriod':'600s','perSeriesAligner':align}],'comparison':'COMPARISON_GT','thresholdValue':threshold,'duration':'600s','trigger':{'count':1},'evaluationMissingData':'EVALUATION_MISSING_DATA_INACTIVE'}}],'documentation':{'content':'Pilot threshold, not an SLO. Inspect logs and trace correlation before retrying any financial action.','mimeType':'text/markdown'}}
        write(out/('alert_'+metric+'.json'),policy)
    print('Rendered',len(metrics),'metrics, dashboard and four alert policies; no resources created.')
if __name__=='__main__':main()
