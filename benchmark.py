"""Repeatable local benchmark. Only uses a disposable SQLite workspace."""
import os,sys,tempfile,subprocess
from pathlib import Path
if os.getenv('EP_DB','sqlite')!='sqlite' or os.getenv('EP_REDIS_HOST'):
    raise SystemExit('Requires SQLite without Redis')
if __name__=='__main__' and len(sys.argv)==1:
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run([sys.executable,'-u',__file__,folder],check=True)
    sys.exit()
import app, storage, time, json, secrets, threading, statistics, math, platform
from concurrent.futures import ThreadPoolExecutor
from urllib.request import Request,build_opener,ProxyHandler
from http.server import ThreadingHTTPServer

def measure(root):
    storage.ROOT=root/'store'
    storage.ROOT.mkdir()
    class Local(app.Handler):
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Local)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url='http://127.0.0.1:'+str(server.server_port)+'/api/v1'
    headers={'Content-Type':'application/json'}
    def http(path,data=None):
        req=Request(url+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
        with build_opener(ProxyHandler({})).open(req,timeout=60) as r:return json.load(r)['data']
    form=dict(username='localtest',password=secrets.token_urlsafe(24))
    http('/setup',form)
    headers['Authorization']='Bearer '+http('/tokens',form)['access_token']
    for i in range(200):
        storage.api(dict(op='put',doc=dict(id=str(i),sku='BR-'+str(i),name='Bolsa '+str(i),price=120,cost=48,spec='Cor: Verde')))
    result={'platform':platform.system()+' '+platform.release(),'python':platform.python_version(),'logical_cpu':os.cpu_count(),'samples':[]}
    for path in ['/products/88','/products','/dashboard?days=7']:
        def request(i):
            start=time.perf_counter()
            x=http(path)
            if path=='/products':assert len(x)==200
            elif path.endswith('88'):assert x['sku']=='BR-88'
            else:assert len(x['days'])==7
            return round((time.perf_counter()-start)*1000,3)
        for i in range(5):request(i)
        for workers in [1,4]:
            with ThreadPoolExecutor(workers) as pool:
                t=time.perf_counter()
                samples=list(pool.map(request,range(100)))
                elapsed=time.perf_counter()-t
            stats=dict(path=path,workers=workers,count=len(samples),median_ms=round(statistics.median(samples),2),
                       p95_ms=round(sorted(samples)[94],2),rps=round(len(samples)/elapsed,2))
            print(stats);result['samples'].append(dict(stats,raw_ms=samples))
    times=[]
    for i in range(5):
        t=time.perf_counter()
        runs=http('/demos',{})
        path='/demos/'+'/'.join(r['id'] for r in runs)
        while not all(r['ended'] for r in runs):
            if time.perf_counter()-t>120:raise TimeoutError()
            time.sleep(.1)
            runs=http(path)
        assert len(runs)==2 and all(len(r['steps'])==7 and r['status']=='需复核' for r in runs)
        times.append(round(time.perf_counter()-t,3))
        print('pair',times[-1])
    result['pair_seconds']=times
    out=app.R/'docs'/'benchmark.json'
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),'utf8')
    server.shutdown()
if __name__=='__main__':measure(Path(sys.argv[1]))
