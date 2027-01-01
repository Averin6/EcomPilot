import os,sys,json,subprocess,io,base64,urllib.request,zipfile,tempfile,csv,re
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
R=Path(__file__).resolve().parent
os.chdir(R)
sys.path.insert(0,str(R/'vendor'))
os.environ.update(PYTHONUTF8='1',PYTHONPATH=os.pathsep.join(
    filter(None,(str(R/'vendor'),os.environ.get('PYTHONPATH')))))
from backend.engine import agent, model, run, metered, execute_step
from backend.http import Handler

if __name__=='__main__':
    import webbrowser
    bind='0.0.0.0' if os.environ.get('EP_CONTAINER')=='1' else '127.0.0.1'
    try:server=ThreadingHTTPServer((bind,8766),Handler)
    except OSError:
        if '--open' in sys.argv:webbrowser.open('http://127.0.0.1:8766/showcase')
        raise SystemExit(1)
    if '--open' in sys.argv:webbrowser.open('http://127.0.0.1:8766/showcase')
    import jobs
    jobs.get(run)
    server.serve_forever()


