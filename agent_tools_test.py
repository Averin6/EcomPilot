import app,agent_runtime as ar, jobs,storage,json,threading,tempfile
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        assert self.path=='/items/A'
        self.send_response(200);self.end_headers();self.wfile.write(b'{"stock":5}')
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
with tempfile.TemporaryDirectory() as tmp:
    storage.ROOT=Path(tmp)
    v=dict(name='Patinete',spec='Potencia:500W',sku='A',price=2199,cost=935,fee=14,tax=0,returns=2,ad=5,acos=25)
    for i,f in [(1,'sample_patinete_eletrico.csv'),(6,'sample-ad-report.csv'),(7,'sample-reviews.csv')]:
        v['csv'+str(i)]=next(app.agent(i).rglob(f)).read_text(encoding='utf-8-sig')
    tools=[dict(id=k,title=k,k=22,opts=dict(skill=k,endpoint='http://127.0.0.1:'+str(server.server_port)+'/items/{{sku}}')) for k in ar.SKILLS]
    n=dict(k=21,opts=dict(mode='local',goal='test',limit=8),tools=tools)
    out=jobs.perform(app.run,n,v,None,[],'',{})[0]
    assert out['agentCount']=='8' and 'stock' in out['httpValue']
    for r in json.loads(out['agentTrace']):
        assert out[r['field']]
        print(r['name'],len(out[r['field']]))
    n['opts']['mode']='api'
    for bad in ['{}','{"tool":"not-granted"}','{"tool":"copy"}']:
        try:ar.agent(n,v,lambda *a,**kw:bad,{'model':'local','url':'test'},'')
        except ValueError:pass
        else:raise AssertionError('unexpected permission')
    with ar.closing(storage.connect()) as c:c.executescript(ar.DDL)
    m=dict(project='one',sku='A',job='first',opts=dict(action='write',slot='notes',source='name'))
    ar.memory(m,v);m['opts']['action']='read'
    assert ar.memory(m,v)['memory']=='Patinete'
    assert not ar.memory(dict(m,project='two'),v)['memory']
    print('PASS')
server.shutdown()


