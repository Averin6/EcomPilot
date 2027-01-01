"""Only used by isolated browser tests. Every page logs in via the real HTTP endpoint."""
import secrets
import tempfile
import threading
from pathlib import Path
from http.server import ThreadingHTTPServer

import storage
from app import Handler, R

_password=secrets.token_urlsafe(24)


def sign_in(page,server):
    assert storage.ROOT.resolve()!=(R/'data').resolve() and server.server_port!=8766
    url='http://127.0.0.1:'+str(server.server_port)
    client=page.request
    first=not client.get(url+'/api/v1/setup').json()['data']['initialized']
    path='/api/v1/setup' if first else '/api/v1/sessions'
    res=client.post(url+path,headers={'Origin':url},data={'username':'test_manager','password':_password})
    assert res.status==201
    return url


def isolated(page):
    global folder
    folder=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    storage.ROOT=Path(folder.name)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return sign_in(page,server)
