"""Operator-only Cloud Tasks enqueue. Dry run unless --apply."""
import argparse,datetime as dt,json,re
from urllib.parse import urlsplit
def main():
    p=argparse.ArgumentParser()
    for arg in ('project','location','queue','worker-url','service-account'):p.add_argument('--'+arg,required=True)
    p.add_argument('--apply',action='store_true');a=p.parse_args()
    u=urlsplit(a.worker_url)
    if u.scheme!='https' or not u.hostname or not u.hostname.endswith('.run.app') or u.path not in ('','/') or u.query or u.fragment or u.username:p.error('Expected the private Cloud Run worker HTTPS origin.')
    if not re.fullmatch(r'[A-Za-z0-9._-]+',a.queue):p.error('Invalid queue.')
    from google.cloud import tasks_v2
    from google.api_core.exceptions import AlreadyExists
    client=tasks_v2.CloudTasksClient()
    parent=client.queue_path(a.project,a.location,a.queue)
    day=dt.datetime.now(dt.timezone.utc).date().isoformat()
    task={'name':client.task_path(a.project,a.location,a.queue,'daily-'+day),'http_request':{'http_method':tasks_v2.HttpMethod.POST,'url':a.worker_url.rstrip('/')+'/daily','headers':{'Content-Type':'application/json'},'body':json.dumps({'day':day}).encode(),'oidc_token':{'service_account_email':a.service_account,'audience':a.worker_url.rstrip('/')}}}
    print('Daily task',day,'apply:',a.apply)
    if a.apply:
        try:client.create_task(request={'parent':parent,'task':task},timeout=20,retry=None)
        except AlreadyExists:print('Task already exists.')
if __name__=='__main__':main()
