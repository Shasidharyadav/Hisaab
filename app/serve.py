"""Shell-free container entrypoint; production is the image default."""
import os
import uvicorn

def main():
    port=int(os.environ.get('PORT','8080'))
    if not 1<=port<=65535:raise RuntimeError('Invalid PORT')
    # Compose sets an exact loopback origin and publishes only to host loopback.
    host = '0.0.0.0' if os.getenv('HISAAB_MODE') == 'production' or os.getenv('HISAAB_LOCAL_ORIGIN') else '127.0.0.1'
    concurrency=int(os.getenv('HISAAB_HTTP_CONCURRENCY','40'))
    if not 8<=concurrency<=256:raise RuntimeError('HISAAB_HTTP_CONCURRENCY must be 8–256')
    uvicorn.run('app.main:app',host=host,port=port,access_log=False,
                proxy_headers=True,forwarded_allow_ips=os.getenv('HISAAB_TRUSTED_PROXY_IPS','127.0.0.1'),
                ws_max_size=65536,limit_concurrency=concurrency,timeout_keep_alive=5)

if __name__=='__main__':main()
