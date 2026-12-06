"""Shared fixtures: a real app server on a free loopback port with a disposable database."""
import os
import subprocess
import sys
import time
import urllib.request
import pytest


@pytest.fixture
def server(tmp_path):
    import socket
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port=s.getsockname()[1]
    env=dict(os.environ, HISAAB_DB=str(tmp_path/'browser.sqlite3'))
    env.pop('GOOGLE_CLOUD_PROJECT',None)
    p=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    url=f'http://127.0.0.1:{port}'
    try:
        for _ in range(100):
            try:
                with urllib.request.urlopen(url+'/api/config',timeout=.2): break
            except OSError: time.sleep(.1)
        else: raise RuntimeError('Application failed to start')
        yield url
    finally:
        p.terminate()
        try:p.wait(timeout=10)
        except subprocess.TimeoutExpired:p.kill()
