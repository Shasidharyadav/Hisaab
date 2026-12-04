"""Shell-free container entrypoint; production is the image default."""
import os
import uvicorn

def main():
    port=int(os.environ.get('PORT','8080'))
    if not 1<=port<=65535:raise RuntimeError('Invalid PORT')
    uvicorn.run('app.main:app',host='0.0.0.0',port=port,access_log=False,
                proxy_headers=True,forwarded_allow_ips=os.getenv('HISAAB_TRUSTED_PROXY_IPS','127.0.0.1'),
                ws_max_size=65536,limit_concurrency=40,timeout_keep_alive=5)

if __name__=='__main__':main()
