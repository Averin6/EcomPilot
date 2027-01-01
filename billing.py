"""Metering for foreground and queued model calls. Prices in USD."""
import contextvars, time, math, csv, io, base64
from contextlib import closing
from decimal import Decimal
import storage
scope=contextvars.ContextVar('meter',default=('',-1,'前台',''))
DDL="""
CREATE TABLE IF NOT EXISTS prices(model TEXT PRIMARY KEY,pin REAL,pout REAL,pimg REAL);
CREATE TABLE IF NOT EXISTS meter(id INTEGER PRIMARY KEY,created INTEGER,job TEXT,idx INTEGER,node TEXT,sku TEXT,model TEXT,kind TEXT,status TEXT,tin INTEGER,tout INTEGER,images INTEGER,usd REAL,pin REAL,pout REAL,pimg REAL);
CREATE INDEX IF NOT EXISTS meter_job ON meter(job,idx,node);
"""
def now():return time.time_ns()//1000000
def record(d,func,w):
    n=d['step']
    text=n==14 or (n in [3,4,5] and d.get('ai'))
    image=(n in (18,19) and not d.get('demo')) or (n==9 and d.get('gen'))
    if not text and not image:return func(d,w)
    job,idx,node,sku=scope.get()
    model=d.get('lm' if text else 'im' if n==9 else 'model','') or '未指定'
    with closing(storage.connect()) as c,c:
        c.executescript(DDL)
        price=c.execute('SELECT pin,pout,pimg FROM prices WHERE model=?',(model,)).fetchone()
        pi,po,pg=price or (None,None,None)
        event=c.execute("INSERT INTO meter(created,job,idx,node,sku,model,kind,status,pin,pout,pimg) VALUES(?,?,?,?,?,?,?,'调用中',?,?,?)",(now(),job,idx,node,sku or d.get('sku',''),model,'文本' if text else '图片',pi,po,pg)).lastrowid
    ti=to=amt=ni=None;status='失败'
    try:
        result=func(d,w)
        status='未计价'
        if text:
            u=d.get('_response_usage') or {}
            if isinstance(u,dict):
                ti=u.get('prompt_tokens',u.get('input_tokens'));to=u.get('completion_tokens',u.get('output_tokens'))
            ti=ti if type(ti)==int and 0<=ti<10**15 else None
            to=to if type(to)==int and 0<=to<10**15 else None
            if None not in (pi,po,ti,to):amt=float((Decimal(str(pi))*ti+Decimal(str(po))*to)/1000000)
        else:ni=1;amt=pg
        if amt is not None:status='已估算'
        return result
    finally:
        with closing(storage.connect()) as c,c:
            c.execute('UPDATE meter SET status=?,tin=?,tout=?,images=?,usd=? WHERE id=?',(status,ti,to,ni,amt,event))
def api(c,d):
    if d['op']=='price':
        model=d['model'].strip()
        if not model:raise ValueError('请输入模型 ID')
        def number(x):
            if x in (None,''):return None
            v=float(x)
            if not math.isfinite(v) or not 0<=v<=1000000:raise ValueError('无效单价')
            return v
        c.execute('INSERT OR REPLACE INTO prices VALUES(?,?,?,?)',(model,number(d.get('pin')),number(d.get('pout')),number(d.get('pimg'))))
        return True
    args=[];where=' WHERE 1=1'
    for k in ['job','model','sku']:
        if d.get(k):where+=' AND m.'+k+'=?';args.append(d[k])
    for key,op in [('since','>='),('until','<')]:
        if d.get(key):where+=' AND m.created'+op+'?';args.append(int(d[key]))
    query=' FROM meter m LEFT JOIN jobs j ON m.job=j.id'+where
    if d['op']=='cost_csv':
        b=io.StringIO(newline='');writer=csv.writer(b);writer.writerow(['时间','任务','SKU','节点','模型','类型','状态','输入 tokens','输出 tokens','图片','输入/百万','输出/百万','每张','估算 USD'])
        for r in c.execute("SELECT datetime(m.created/1000,'unixepoch','localtime'),coalesce(j.title,'前台'),m.sku,m.node,m.model,m.kind,m.status,m.tin,m.tout,m.images,m.pin,m.pout,m.pimg,m.usd"+query+' ORDER BY m.id DESC',args):
            writer.writerow(["'"+x if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')) else x for x in r])
        return base64.b64encode(b.getvalue().encode('utf-8-sig')).decode()
    return dict(prices=[dict(r) for r in c.execute('SELECT * FROM prices ORDER BY model')],
        rows=[dict(r) for r in c.execute('SELECT m.*,j.title'+query+' ORDER BY m.id DESC LIMIT 200',args)],
        totals=dict(c.execute('SELECT count(*) calls,coalesce(sum(usd),0) usd,count(*)-count(usd) unknown,coalesce(sum(tin),0) tin,coalesce(sum(tout),0) tout,coalesce(sum(images),0) pics'+query,args).fetchone()))
