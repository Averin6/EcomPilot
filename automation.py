"""Timer persistence and stage-level recovery for EcomPilot."""
import time,uuid,threading,datetime as dt,json
from contextlib import closing
import storage,billing
from backend import broker
DDL=billing.DDL+"""
CREATE TABLE IF NOT EXISTS timers(id TEXT PRIMARY KEY,title TEXT,spec BLOB,workers INTEGER,frequency TEXT,minutes INTEGER,due INTEGER,enabled INTEGER,external INTEGER,requires TEXT,lastjob TEXT,stamp INTEGER);
CREATE TABLE IF NOT EXISTS lineage(job TEXT PRIMARY KEY,parent TEXT,timer TEXT,reused INTEGER);
CREATE TABLE IF NOT EXISTS reused(job TEXT,idx INTEGER,node TEXT,PRIMARY KEY(job,idx,node));
"""
def now():return time.time_ns()//1000000
def advance(due,kind,minutes,t):
    if kind=='once':return due
    if kind=='interval':
        gap=minutes*60000
        return due+max(1,(t-due)//gap+1)*gap
    when=dt.datetime.fromtimestamp(due/1000);days=1 if kind=='daily' else 7
    when+=dt.timedelta(days=max(1,(dt.datetime.fromtimestamp(t/1000)-when).days//days)*days)
    while when.timestamp()*1000<=t:when+=dt.timedelta(days=days)
    return round(when.timestamp()*1000)

class Extensions:
    def setup(self,c):
        c.executescript(DDL)
        c.execute("UPDATE meter SET status='中断' WHERE status='调用中'")
        c.execute("UPDATE timers SET enabled=-1 WHERE enabled=1 AND external=1")
        self.timer_keys={}
    def enqueue(self,c,d,parent='',timer=''):
        from jobs import check_graph,encode
        s=d['snapshot'];check_graph(s)
        jid=uuid.uuid4().hex;workers=max(1,min(int(d['workers']),6))
        external=bool(d.get('external'));self.keys[jid]=d.get('secrets',{})
        s["requires"]=[k for k,v in self.keys[jid].items() if v]
        c.execute("INSERT INTO jobs(id,project,title,status,created,total,workers,snapshot,external) VALUES(?,?,?,'排队中',?,?,?,?,?)",(jid,s['project'],s['title'],now(),len(s['rows'])*len(s['nodes']),workers,encode(s),int(external)))
        c.executemany("INSERT INTO stages(job,idx,node,sku,title,status) VALUES(?,?,?,?,?,'等待')",((jid,i,n['id'],row['row'].get('sku') or str(i+1),n['title']) for i,row in enumerate(s['rows']) for n in s['nodes']))
        c.execute('INSERT INTO lineage VALUES(?,?,?,0)',(jid,parent,timer))
        broker.publish(c,jid)
        self.wake.set();return jid
    def timer_loop(self):
        from jobs import decode
        while True:
            try:
                with self.lock,closing(storage.connect()) as c,c:
                    t=now()
                    for r in c.execute('SELECT * FROM timers WHERE enabled=1 AND due<=? ORDER BY due',(t,)).fetchall():
                        key=r['id']
                        if r['lastjob'] and c.execute('SELECT 1 FROM jobs WHERE id=? AND ended IS NULL',(r['lastjob'],)).fetchone():continue
                        if r['external'] and key not in self.timer_keys:
                            c.execute('UPDATE timers SET enabled=-1 WHERE id=?',(key,));continue
                        spec=decode(r['spec'])
                        jid=self.enqueue(c,dict(snapshot=spec,external=r['external'],workers=r['workers'],secrets=self.timer_keys.get(key,{})),timer=key)
                        due=advance(r['due'],r['frequency'],r['minutes'],now())
                        enabled=2 if r['frequency']=='once' else 1
                        c.execute('UPDATE timers SET lastjob=?,due=?,enabled=? WHERE id=?',(jid,due,enabled,key))
                        if enabled==2:self.timer_keys.pop(key,None)
            except Exception:
                import traceback
                traceback.print_exc()
            time.sleep(.7)
    def timer_api(self,c,d):
        from jobs import check_graph,encode,decode
        op=d['op'];tid=d.get('timer')
        if op=='timers':
            return [dict(r) for r in c.execute('SELECT id,title,frequency,minutes,due,enabled,external,lastjob,workers FROM timers ORDER BY stamp DESC')]
        if op=='timer_add':
            s=d['snapshot'];check_graph(s)
            kind=d['frequency'];gap=int(d.get('minutes',60));due=int(d['due'])
            if kind not in ['once','interval','daily','weekly'] or not 1<=gap<=525600 or due<=now() or due>4102444800000:raise ValueError('请选择未来的时间和有效间隔')
            tid=uuid.uuid4().hex;tokens=d.get('secrets',{})
            requires=[k for k,v in tokens.items() if v]
            c.execute('INSERT INTO timers VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(tid,s['title'],encode(s),d['workers'],kind,gap,due,1,int(bool(d.get('external'))),json.dumps(requires),'',now()))
            self.timer_keys[tid]=tokens
            return tid
        r=c.execute('SELECT * FROM timers WHERE id=?',(tid,)).fetchone()
        if not r:raise ValueError('计划不存在')
        if op=='timer_delete':
            c.execute('DELETE FROM timers WHERE id=?',(tid,));self.timer_keys.pop(tid,None)
        elif op=='timer_pause':c.execute('UPDATE timers SET enabled=0 WHERE id=?',(tid,))
        elif op=='timer_info':
            return destinations(decode(r['spec']),json.loads(r['requires']) if tid not in self.timer_keys else [])
        elif op=='timer_resume':
            if r['enabled']==2:raise ValueError('单次计划已结束')
            if tid not in self.timer_keys:
                tokens=d.get('secrets',{})
                if any(not tokens.get(k) for k in json.loads(r['requires'])):raise ValueError('请补充凭证')
                self.timer_keys[tid]=tokens
            self.timer_keys[tid].update({k:v for k,v in d.get('secrets',{}).items() if v})
            due=int(d.get('due') or r['due'])
            if due<=now():due=advance(due,r['frequency'],r['minutes'],now()) if r['frequency']!='once' else now()+1500
            c.execute('UPDATE timers SET enabled=1,due=? WHERE id=?',(due,tid))
        else:raise ValueError('未知操作')
        return True
    def retry(self,c,d):
        from jobs import decode
        jid=d['id'];old=c.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone()
        if not old or old['status'] not in ('失败','部分失败','中断','已取消'):raise ValueError('只能续跑有未完成节点的任务')
        s=decode(old['snapshot'])
        saved=c.execute('SELECT * FROM stages WHERE job=?',(jid,)).fetchall()
        pending=[r for r in saved if r['status'] in ('失败','中断','已取消','阻塞','等待','待确认','运行中')]
        if not pending:raise ValueError('没有可续跑的节点')
        ids={r['node'] for r in pending}
        if d['op']=='retry_info':
            return dict(reused=len(saved)-len(pending),pending=len(pending),targets=destinations(s,s.get("requires",[]),ids),
                        errors=[dict(idx=r['idx'],node=r['node'],sku=r['sku'],title=r['title'],error=r['err']) for r in pending if r['status']=='失败'])
        if any(not d.get("secrets",{}).get(k) for k in ids.intersection(s.get("requires",[]))):raise ValueError("请补充凭证")
        # Local repairs are applied only to the failed node and its downstream path.
        for edit in d.get('fixes',[]):
            i=edit['idx'];a=edit['node'];patch=edit['patch']
            if not any(r['idx']==i and r['node']==a and r['status']=='失败' for r in pending):raise ValueError('只允许修正失败节点')
            if not isinstance(patch,dict) or any(k not in 'name price cost spec fee tax returns ad acos copy voice prompt prompts httpValue aiText csv1 csv6 csv7'.split() or not isinstance(v,(str,int,float)) for k,v in patch.items()):raise ValueError('修正请输入商品或文案字段的 JSON 对象')
            s.setdefault('patches',{}).setdefault(str(i),{}).setdefault(a,{}).update(patch)
            if next(n for n in s['nodes'] if n['id']==a)['k'] in (15,19):s['rows'][i]['row'].update(patch)
        s['title']=old['title'].split(' · 续跑')[0]+' · 续跑'
        new=self.enqueue(c,dict(snapshot=s,workers=old['workers'],external=old['external'],secrets=d.get('secrets',{})),parent=jid)
        c.execute("""INSERT INTO reused SELECT ?,idx,node FROM stages WHERE job=? AND status IN ('已完成','完成','已确认','需复核','模拟完成','固定','已跳过','异常分流','异常跳过','未命中')""",(new,jid))
        c.execute("""UPDATE stages AS dest SET (status,ins,outs)=(SELECT status,ins,outs FROM stages WHERE job=? AND idx=dest.idx AND node=dest.node)
                     WHERE job=? AND EXISTS(SELECT 1 FROM reused WHERE job=? AND idx=dest.idx AND node=dest.node)""",(jid,new,new))
        c.execute('UPDATE lineage SET reused=(SELECT count(*) FROM reused WHERE job=?) WHERE job=?',(new,new))
        return new

def destinations(s,requires,ids=None):
    data=[]
    for n in s['nodes']:
        a=n['id'];o=n.get('opts',{})
        if ids is not None and a not in ids:continue
        url=s.get('models',{}).get(a,{}).get('url') or o.get('endpoint')
        if url and url!='http://127.0.0.1:8766/demo/product':
            data.append(dict(node=a,title=n['title'],url=url,required=a in requires))
    return data

