import hashlib,hmac,secrets,json,time,uuid,urllib.error
from contextlib import closing
import storage
DDL="""
CREATE TABLE IF NOT EXISTS hooks(id TEXT PRIMARY KEY,title TEXT,spec BLOB,workers INTEGER,external INTEGER,digest TEXT,created INTEGER);
CREATE TABLE IF NOT EXISTS events(hook TEXT,event TEXT,job TEXT,PRIMARY KEY(hook,event));
CREATE INDEX IF NOT EXISTS event_job ON events(job);
CREATE TABLE IF NOT EXISTS versions(id TEXT PRIMARY KEY,project TEXT,title TEXT,graph BLOB,created INTEGER);
CREATE TABLE IF NOT EXISTS attempts(job TEXT,idx INTEGER,node TEXT,num INTEGER,err TEXT,created INTEGER);
CREATE INDEX IF NOT EXISTS attempt_job ON attempts(job,idx,node);
"""
def now():return time.time_ns()//1000000
def digest(token):return hashlib.sha256(token.encode()).hexdigest()
def api(q,c,d):
    from jobs import check_graph,encode,decode
    op=d['op']
    if op=='hook_add':
        s=d['snapshot'];check_graph(s)
        key=uuid.uuid4().hex;token=secrets.token_urlsafe(32)
        c.execute('INSERT INTO hooks VALUES(?,?,?,?,?,?,?)',(key,s['title'],encode(s),int(d['workers']),int(bool(d.get('external'))),digest(token),now()))
        q.hookkeys[key]=d.get('secrets',{})
        return dict(key=key,token=token)
    if op=='hooks':
        return [dict(r,active=not r['external'] or r['id'] in q.hookkeys) for r in c.execute('SELECT id,title,external,created,(SELECT count(*) FROM events WHERE hook=hooks.id) hits FROM hooks ORDER BY created DESC')]
    if op=='hook_delete':
        c.execute('DELETE FROM hooks WHERE id=?',(d['key'],));q.hookkeys.pop(d['key'],None);return True
    if op=='version_add':
        key=uuid.uuid4().hex
        c.execute('INSERT INTO versions VALUES(?,?,?,?,?)',(key,d['project'],d['title'][:80],encode(d['graph']),now()))
        return key
    if op=='versions':return [dict(r) for r in c.execute('SELECT id,title,created FROM versions WHERE project=? ORDER BY created DESC',(d['project'],))]
    if op=='version_get':
        r=c.execute('SELECT graph FROM versions WHERE project=? AND id=?',(d['project'],d['key'])).fetchone()
        if not r:raise ValueError('找不到版本')
        return decode(r[0])
    if op=='monitor':
        start=now()-int(d['days'])*86400000
        rows=[dict(r) for r in c.execute("""SELECT id,title,status,created,started,ended,
        (SELECT count(DISTINCT idx) FROM stages WHERE job=j.id) products,
        (SELECT count(*) FROM attempts WHERE job=j.id AND num>1) retries,
        (SELECT count(*) FROM stages WHERE job=j.id AND status='异常分流') handled,
        (SELECT event FROM events WHERE job=j.id) event,
        (SELECT timer FROM lineage WHERE job=j.id) timer
        FROM jobs j WHERE created>=? ORDER BY created DESC""",(start,))]
        cost=c.execute('SELECT coalesce(sum(usd),0),count(*)-count(usd) FROM meter WHERE created>=?',(start,)).fetchone()
        return dict(rows=rows,cost=cost[0],unknown=cost[1],errors=[dict(r) for r in c.execute('SELECT * FROM attempts WHERE created>=? AND err!="" ORDER BY created DESC LIMIT 30',(start,))])

def receive(h,q):
    from jobs import decode
    # Handler.route validates the configured desktop or container host before dispatch.
    key=h.path[7:]
    try:
        size=int(h.headers.get('Content-Length',0))
        if not 0<size<=65536:return h.send_error(413)
        body=json.loads(h.rfile.read(size))
        if not isinstance(body,dict) or set(body)-{'event','product'}:raise ValueError()
        event=body['event'];patch=body.get('product',{})
        if not isinstance(event,str) or not 1<=len(event.strip())<=100 or not isinstance(patch,dict):raise ValueError()
        if any(k not in ('name','spec','price','cost','sku') or type(v) not in (int,float,str) for k,v in patch.items()):raise ValueError()
        with q.lock,closing(storage.connect()) as c,c:
            r=c.execute('SELECT * FROM hooks WHERE id=?',(key,)).fetchone()
            auth=h.headers.get('Authorization','')
            if not r or not auth.startswith('Bearer ') or not hmac.compare_digest(r['digest'],digest(auth[7:])):return h.send_error(401)
            old=c.execute('SELECT job FROM events WHERE hook=? AND event=?',(key,event)).fetchone()
            if old:job=old[0]
            else:
                if r['external'] and key not in q.hookkeys:return h.send_error(409)
                s=decode(r['spec'])
                if patch:
                    if len(s['rows'])!=1:raise ValueError()
                    s['rows'][0]['row'].update(patch)
                job=q.enqueue(c,dict(snapshot=s,workers=r['workers'],external=r['external'],secrets=q.hookkeys.get(key,{})))
                c.execute('INSERT INTO events VALUES(?,?,?)',(key,event,job))
    except (KeyError,ValueError,TypeError):return h.send_error(400)
    h.send_response(200 if old else 202);h.send_header('Content-Type','application/json');h.end_headers()
    h.wfile.write(json.dumps(dict(job=job,duplicate=bool(old))).encode())

def attempt(job,i,node,num,err=''):
    with closing(storage.connect()) as c,c:
        c.execute('INSERT INTO attempts VALUES(?,?,?,?,?,?)',(job,i,node,num,err,now()))
def transient(e):
    if isinstance(e,urllib.error.HTTPError):return e.code in (408,429,500,502,503,504)
    return isinstance(e,(TimeoutError,ConnectionError,urllib.error.URLError)) or str(e).startswith(tuple('HTTP '+str(v)+' ' for v in (408,429,500,502,503,504)))

