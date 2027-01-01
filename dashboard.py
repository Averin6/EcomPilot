"""Read the local operating ledger and launch a paired, offline case."""
from contextlib import closing
from datetime import date, datetime, timedelta
import storage, jobs
import product_view as case


def overview(c, days):
    if days not in (7, 14, 30):
        raise ValueError('请选择 7、14 或 30 天')
    today = date.today()
    start = today - timedelta(days=days-1)
    dates = [(start + timedelta(days=i)).isoformat() for i in range(days)]
    bounds = tuple(int(datetime.combine(day, datetime.min.time()).timestamp()*1000)
                   for day in (start, today + timedelta(days=1)))
    c.execute('BEGIN')
    rows = [dict(r) for r in c.execute("""
        SELECT j.id,j.project,j.title,j.status,j.created,j.ended,
          date(j.created/1000,'unixepoch','localtime') day,
          (SELECT count(DISTINCT idx) FROM stages WHERE job=j.id) units,
          (SELECT count(*) FROM attempts WHERE job=j.id AND num>1) retries,
          EXISTS(SELECT 1 FROM docs WHERE kind='projects' AND id=j.project) saved
        FROM jobs j WHERE j.created>=? AND j.created<? ORDER BY created DESC,rowid DESC
    """, bounds)]
    assets = dict(c.execute("""SELECT kind,count(DISTINCT digest) FROM assets
        WHERE stamp>=? AND stamp<? GROUP BY kind""",bounds))
    calls, cost, unknown = c.execute("""SELECT count(*),coalesce(sum(usd),0),count(*)-count(usd)
        FROM meter WHERE created>=? AND created<?""",bounds).fetchone()
    return dict(days=dates, rows=rows, assets=assets, calls=calls, cost=cost, unknown=unknown,
                demo=latest(c))


def latest(c):
    pair = c.execute('SELECT a,b FROM case_pairs ORDER BY rowid DESC LIMIT 1').fetchone()
    if not pair:
        return []
    return progress(c,pair)


def progress(c, pair):
    runs=[]
    for jid in pair:
        r=c.execute('SELECT id,status,ended,title FROM jobs WHERE id=? AND project=?',(jid,case.PID)).fetchone()
        if not r:
            return []
        steps=[dict(x) for x in c.execute('SELECT title,status,end FROM stages WHERE job=? ORDER BY rowid',(jid,))]
        runs.append(dict(r,steps=steps))
    return runs


def launch(q):
    # Keep both submissions in one transaction, even when two tabs click together.
    with q.lock, closing(storage.connect()) as c, c:
        c.execute('BEGIN IMMEDIATE')
        last=latest(c)
        if any(not r['ended'] for r in last):
            return last
        saved=c.execute("SELECT body FROM docs WHERE kind='projects' AND id=?",(case.PID,)).fetchone()
        if saved:
            p=jobs.decode(saved[0])
            if not case.is_bag(p) or p.get('archived'):
                raise ValueError('案例已修改或归档，为保留编辑内容，本次未启动。请在商品中心查看该商品。')
        else:
            doc=case.example()
            c.execute("INSERT INTO docs VALUES('projects',?,?,1,?,?)",
                      (case.PID,doc['name'],jobs.stamp(),jobs.encode(doc)))
            storage.capture(c,doc)
        pair=[q.enqueue(c,case.request(v)) for v in 'AB']
        c.execute('INSERT INTO case_pairs(a,b) VALUES(?,?)',pair)
        return progress(c,pair)


def api(d,q):
    if d['op']=='launch':
        return launch(q)
    with closing(storage.connect()) as c:
        if d['op']=='dashboard':
            return overview(c,int(d['days']))
        if d['op']=='progress' and len(d['pair'])==2:
            return progress(c,d['pair'])
    raise ValueError('不支持的仪表盘操作')

