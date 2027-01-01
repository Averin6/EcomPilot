"""Live canvas data. Record timing metadata without prompts, credentials or tool payloads."""
from contextlib import closing,contextmanager
import time,storage
DDL="""
CREATE TABLE IF NOT EXISTS live_events(
 id INTEGER PRIMARY KEY,job TEXT,idx INTEGER,node TEXT,attempt INTEGER,
 kind TEXT,label TEXT,tool TEXT,start INTEGER,end INTEGER,status TEXT);
CREATE INDEX IF NOT EXISTS event_scope ON live_events(job,idx,id);
"""
def now():return time.time_ns()//1000000

@contextmanager
def span(n,kind,label,tool=''):
    if not n.get('job'):
        yield
        return
    with closing(storage.connect()) as c,c:
        key=c.execute("INSERT INTO live_events(job,idx,node,attempt,kind,label,tool,start,status) VALUES(?,?,?,?,?,?,?,?,'运行中')",
                      (n['job'],n['idx'],n['id'],n['attempt'],kind,label,tool,now())).lastrowid
    status='失败'
    try:
        yield
        status='完成'
    finally:
        with closing(storage.connect()) as c,c:
            c.execute('UPDATE live_events SET end=?,status=? WHERE id=?',(now(),status,key))

def feed(c,d):
    from jobs import decode,check_graph
    jid=d['id'];i=int(d.get('idx',0))
    c.execute('BEGIN')
    job=c.execute('SELECT title,status,started,ended,total FROM jobs WHERE id=?',(jid,)).fetchone()
    if not job:raise ValueError('执行记录不存在')
    info=dict(job)
    info['done']=c.execute("SELECT count(*) FROM stages WHERE job=? AND status NOT IN ('等待','运行中','待确认')",(jid,)).fetchone()[0]
    if d.get('init'):
        s=decode(c.execute('SELECT snapshot FROM jobs WHERE id=?',(jid,)).fetchone()[0])
        _,order=check_graph(s)
        nodes={n['id']:n for n in s['nodes']}
        info.update(nodes=[{k:nodes[a][k] for k in ('id','title','k')} for a in order],edges=s['edges'],
                    skus=[x['row'].get('sku') or str(idx+1) for idx,x in enumerate(s['rows'])])
    stages=[dict(r) for r in c.execute("""SELECT node,status,start,end,err,
    EXISTS(SELECT 1 FROM reused r WHERE r.job=s.job AND r.idx=s.idx AND r.node=s.node) reused
    FROM stages s WHERE job=? AND idx=? ORDER BY rowid""",(jid,i))]
    if not stages:raise ValueError('未找到该商品')
    for a in d.get('branches',[])[:100]:
        item=c.execute('SELECT outs FROM stages WHERE job=? AND idx=? AND node=?',(jid,i,a)).fetchone()
        if item:info.setdefault('branches',{})[a]=decode(item[0]).get('data',{}).get('branch')
    events=[dict(r) for r in c.execute('SELECT * FROM live_events WHERE job=? AND idx=? ORDER BY id',(jid,i))]
    for e in events:
        if not e['end'] and job['ended']:e.update(status='中断',end=job['ended'])
    return dict(**info,stages=stages,events=events,now=now())
