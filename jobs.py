"""Persistent local workflow queue. Only the running process holds credentials."""
import base64, concurrent.futures as cf, json, math, re, tempfile, threading, time, uuid, zlib
from contextlib import closing
from pathlib import Path
from urllib.parse import quote,urlsplit
import agent_runtime,live
import automation,billing,operations,expressions,vault
from backend import broker
import storage, batch_io, excel_io, workflow_http

def stamp():return time.time_ns()//1000000
def encode(v):return zlib.compress(json.dumps(v,ensure_ascii=False,separators=(',',':')).encode(),1)
def decode(b):return json.loads(zlib.decompress(b)) if b else {}
def render(s,v,uri=False):
    def get(m):
        key=m[1].strip()
        if key not in v or not str(v[key]).strip():raise ValueError('缺少字段 '+key)
        return quote(str(v[key]),safe='') if uri else str(v[key])
    return re.sub(r'{{([^{}]+)}}',get,s)
def interpolate(s,v):
    def sub(x):
        if isinstance(x,list):return [sub(i) for i in x]
        if isinstance(x,dict):return {k:sub(val) for k,val in x.items()}
        return render(x,v) if isinstance(x,str) else x
    return sub(json.loads(s))
def judge(o,v):
    a=str(v.get(o['field'],'')).strip();b=str(o['value']).strip();op=o['op']
    if op=='empty':return not a
    if op=='filled':return bool(a)
    if not a or not b:raise ValueError('缺少比较字段或值')
    if op=='eq':return a==b
    if op=='ne':return a!=b
    if op=='contains':return b in a
    x,y=float(a),float(b)
    if not all(map(math.isfinite,[x,y])):raise ValueError('需要有效数字')
    return dict(gt=x>y,gte=x>=y,lt=x<y,lte=x<=y)[op]
def check_graph(s):
    ns=s['nodes'];ids=[n['id'] for n in ns]
    if not ids or len(set(ids))!=len(ids) or any(n['k'] not in (*range(20),21,22,23) for n in ns):raise ValueError('节点为空、重复或未知')
    deps={i:[] for i in ids}
    for edge in s['edges']:
        a,b,*port=edge
        if a not in deps or b not in deps:raise ValueError('无效连线')
        deps[b].append((a,port[0] if port else ''))
    roots=[i for i in ids if not deps[i]]
    loops=[n['id'] for n in ns if n['k'] in (15,19)]
    if loops and (loops!=roots or len(loops)!=1 or any(n.get('pin') for n in ns)):raise ValueError('批量流程应只有一个入口，且不能固定输出')
    if not s['rows']:raise ValueError('请先加载商品表')
    resolved=[]
    while len(resolved)<len(ids):
        nextids=[i for i in ids if i not in resolved and all(a in resolved for a,_ in deps[i])]
        if not nextids:raise ValueError('画布包含循环')
        resolved+=nextids
    return deps,resolved

def perform(run,n,v,photo,images,auth,options):
    k=n['k'];o=n.get('opts',{});pics=[];archive=None;label='完成'
    if n.get('pin') and k not in (9,11):return n['output'],n.get('images',[]),None,'固定'
    def call(step,**extra):
        data={**v,'step':step,'ai':False,**extra}
        with tempfile.TemporaryDirectory() as tmp:return run(data,Path(tmp))
    if k in (0,10,11,15,19):
        if k in (15,19):
            if not v.get('name') or not v.get('spec'):raise ValueError('商品名或参数缺失')
            for key in ('cost','price','fee','returns','ad','tax','acos'):
                try:x=float(v[key])
                except (TypeError,ValueError,KeyError):raise ValueError('请修正 '+key)
                if not math.isfinite(x) or x<0 or (key=='price' and not x) or (key not in ('price','cost') and x>100):raise ValueError('请修正 '+key)
        out=v
    elif 1<=k<=8:
        if k in [3,4,5] and (not v.get('name') or not v.get('spec')):raise ValueError('请补充商品名称和参数')
        if k==8 and (not v.get('copy') or not v.get('voice')):raise ValueError('质检需要 copy 和 voice')
        extra={'pics':images[:1],'csv':v.get('csv'+str(k))}
        if options and k in [3,4,5]:extra.update(ai=True,lm=options['model'],url=options['url'],key=auth)
        text=call(k,**extra)
        out={['','market','pricing','copy','prompts','voice','ads','reviews','qa'][k]:text}
        if '已跳过' in text:label='已跳过'
        if k==4 and photo:pics=call(9,photo=photo)
        if k==5:
            titles=['产品全景','主体特写','细节展示','参数说明','场景展示','疑问解答','商品收尾']
            out['board']='\n'.join(f'{i+1} · {titles[i] if i<len(titles) else "补充镜头"} ｜ {line}' for i,line in enumerate(text.splitlines()))
        if k==8 and re.search('❌|需检查|人工确认|⚠|未上传',text):label='需复核'
    elif k==9:
        v.setdefault('name','商品');v.setdefault('spec','');v.setdefault('demo',False)
        out={'图片数':len(images),'文件':'素材包.zip'}
        archive=call(10,pics=images,voice=v.get('voice',''))
    elif k==12:out={'branch':'yes' if judge(o,v) else 'no'}
    elif k==13:
        if not o['template'].strip():raise ValueError('模板不能为空')
        out={'prompt':render(o['template'],v)}
    elif k==14:
        prompt=v.get('prompt','').strip()
        if not prompt:raise ValueError('缺少 prompt')
        if o['mode']=='mock':label='模拟完成';answer='[离线模拟 · 非模型生成] '+prompt
        else:answer=call(14,lm=options['model'],url=options['url'],key=auth,system=o.get('system',''),prompt=prompt)
        out={'aiText':answer,o['dest']:answer}
    elif k==21:out=agent_runtime.agent(n,v,call,options,auth)
    elif k==22:out=agent_runtime.tool(n)
    elif k==23:out=agent_runtime.memory(n,v)
    elif k==16:
        if not re.match(r'^https?://[^/?#{}]+(?:[/?]|$)',o['endpoint']):raise ValueError('主机不可使用变量')
        url=render(o['endpoint'],v,True)
        if not 1<=int(o['timeout'])<=180:raise ValueError('超时时间应为 1 到 180 秒')
        result=call(17,url=url,method=o['method'],headers=interpolate(o['headers'] or '{}',v),body=interpolate(o['jsonBody'],v) if o['method'] not in ('GET','DELETE') and o['jsonBody'].strip() else None,token=auth,timeout=int(o['timeout']))
        value=result['text']
        if o['path'].strip():
            value=json.loads(value)
            for part in o['path'].strip().split('.'):value=value[int(part)] if isinstance(value,list) else value[part]
        out={'httpBody':result['text'],'httpStatus':str(result['status']),'httpValue':value if isinstance(value,str) else json.dumps(value,ensure_ascii=False)}
    else:
        prompt=render(o['template'],v)
        if k==18 and o['reference']=='upstream':photo=images[0] if images else None
        if k==18 and not photo:raise ValueError('缺少参考图')
        sizes=[];mock=o['service']=='demo'
        for _ in range(max(1,min(4,int(o['amount'])))):
            if mock and k==17:r=workflow_http.decode_response(json.dumps(workflow_http.demo({'prompt':prompt})))
            else:r=call(19 if k==18 else 18,demo=mock,photo=photo,prompt=prompt,model=options.get('model','mock'),url=options.get('url',''),size=o['size'],format=o['format'],key=auth)
            pics.append(r['image']);sizes.append(r['size'])
        out={'imageCount':str(len(pics)),'imageSize':', '.join(sizes),'imagePrompt':prompt,'imageSource':'本机模拟图' if mock else options['model']}
        if mock:label='模拟完成'
    return out,pics,archive,label

DDL="""
CREATE TABLE IF NOT EXISTS review_events(job TEXT,idx INTEGER,node TEXT,seq INTEGER,state TEXT,payload BLOB,PRIMARY KEY(job,idx,node,seq));
CREATE TABLE IF NOT EXISTS case_pairs(a TEXT PRIMARY KEY,b TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,project TEXT,title TEXT,status TEXT,created INTEGER,started INTEGER,ended INTEGER,total INTEGER,workers INTEGER,detail TEXT DEFAULT '',snapshot BLOB,external INTEGER);
CREATE TABLE IF NOT EXISTS stages(job TEXT,idx INTEGER,node TEXT,sku TEXT,title TEXT,status TEXT,start INTEGER,end INTEGER,ins BLOB,outs BLOB,err TEXT DEFAULT '',PRIMARY KEY(job,idx,node));
CREATE INDEX IF NOT EXISTS stage_status ON stages(job,status);
"""
class Queue(automation.Extensions):
    def __init__(self,run):
        self.run=run;self.lock=threading.RLock();self.wake=threading.Event();self.keys={}
        with closing(storage.connect()) as c,c:
            c.executescript(DDL+operations.DDL+agent_runtime.DDL+live.DDL);self.setup(c);self.hookkeys={}
            c.execute("UPDATE jobs SET status='中断',ended=?,detail='本机服务曾停止，未自动重复调用' WHERE status IN ('运行中','停止中') OR (external=1 AND status IN ('排队中','待确认'))",(stamp(),))
            c.execute("UPDATE stages SET status='中断',end=? WHERE job IN (SELECT id FROM jobs WHERE status='中断') AND status IN ('运行中','待确认','等待')",(stamp(),))
        threading.Thread(target=self.dispatch,daemon=True).start()
        threading.Thread(target=self.timer_loop,daemon=True).start()

    def api(self,d):
        op=d['op'];jid=d.get('id')
        with self.lock,closing(storage.connect()) as c,c:
            if op=='live':return live.feed(c,d)
            if op.startswith('memory_'):return agent_runtime.manage(c,d)
            if op.startswith('vault_'):return vault.api(c,d)
            if op=='library':return [dict(x) for x in c.execute("SELECT v.id,v.project,v.title,v.created,d.title AS projectTitle FROM versions v LEFT JOIN docs d ON d.id=v.project AND d.kind='projects' ORDER BY v.created DESC")]
            if op.startswith(('hook','version')) or op=='monitor':return operations.api(self,c,d)
            if op=='submit':return self.enqueue(c,d)
            if op.startswith('timer'):return self.timer_api(c,d)
            if op in ('retry_info','retry'):return self.retry(c,d)
            if op in ('price','costs','cost_csv'):return billing.api(c,d)
            if op=='list':
                return [dict(r) for r in c.execute("""SELECT id,project,title,status,created,started,ended,total,workers,detail,
                (SELECT parent FROM lineage WHERE job=id) parent,(SELECT timer FROM lineage WHERE job=id) timer,
                (SELECT reused FROM lineage WHERE job=id) reused,
                (SELECT count(*) FROM meter WHERE job=jobs.id) calls,(SELECT sum(usd) FROM meter WHERE job=jobs.id) usd,
                (SELECT count(*) FROM meter WHERE job=jobs.id AND usd IS NULL) unknown,
                (SELECT count(*) FROM stages WHERE job=id AND status NOT IN ('等待','待确认','运行中')) done,
                (SELECT count(*) FROM stages WHERE job=id AND status='运行中') active
                ,(SELECT count(*) FROM review_events WHERE job=jobs.id) reviewCount,
                (SELECT MIN(CASE COALESCE((SELECT state FROM review_events ev
                    WHERE ev.job=st.job AND ev.idx=st.idx AND ev.node=st.node ORDER BY seq DESC LIMIT 1),'')
                    WHEN '驳回修改' THEN 1 WHEN '复核通过' THEN 3 ELSE 2 END)
                 FROM stages st WHERE st.job=jobs.id AND st.status='需复核') reviewLevel
                FROM jobs ORDER BY created DESC LIMIT 300""")]
            row=c.execute("SELECT status FROM jobs WHERE id=?",(jid,)).fetchone()
            if not row:raise ValueError('任务不存在')
            if op=='detail':return [dict(r) for r in c.execute("""SELECT idx,node,sku,title,status,start,end,err,
                (SELECT state FROM review_events e WHERE e.job=s.job AND e.idx=s.idx AND e.node=s.node ORDER BY seq DESC LIMIT 1) reviewState,(SELECT count(*) FROM attempts t WHERE t.job=s.job AND t.idx=s.idx AND t.node=s.node AND num>1) retries,EXISTS(SELECT 1 FROM reused r WHERE r.job=s.job AND r.idx=s.idx AND r.node=s.node) reused,
                (SELECT sum(usd) FROM meter m WHERE m.job=s.job AND m.idx=s.idx AND m.node=s.node) usd FROM stages s WHERE job=? ORDER BY idx,rowid""",(jid,))]
            if op=='stage':
                r=c.execute('SELECT ins,outs FROM stages WHERE job=? AND idx=? AND node=?',(jid,d['idx'],d['node'])).fetchone()
                val=decode(r['outs']);return dict(inputs=decode(r['ins']),outputs=val.get('data',{}),pictures=val.get('pics',[]),file=val.get('file'))
            if op=='cancel':
                if row[0]=='运行中':c.execute("UPDATE jobs SET status='停止中' WHERE id=?",(jid,))
                elif row[0] in ('排队中','待确认'):self.finish(c,jid,'已取消')
                return True
            if op=='approve':
                if row[0]!='待确认':raise ValueError('任务状态已改变')
                c.execute("UPDATE stages SET status='已确认',end=? WHERE job=? AND status='待确认'",(stamp(),jid))
                c.execute("UPDATE jobs SET status='排队中' WHERE id=?",(jid,))
                broker.publish(c,jid)
                self.wake.set();return True
            if op in ('zip','excel'):
                s=decode(c.execute('SELECT snapshot FROM jobs WHERE id=?',(jid,)).fetchone()[0])
                items=[dict(row={**dict.fromkeys(('name','price','cost'),''),**x['row'],'sku':x['row'].get('sku') or str(i+1)},steps=[],files=[],error='',status='完成') for i,x in enumerate(s['rows'])]
                for r in c.execute('SELECT * FROM stages WHERE job=? ORDER BY idx,rowid',(jid,)):
                    item=items[r['idx']];out=decode(r['outs'])
                    if out.get('file'):item['files'].append(out['file'])
                    item['steps'].append(dict(title=r['title'],status=r['status'],data=out.get('data',{})))
                    if r['err'] and r['status']!='异常分流':item.update(status='失败',error=r['err'])
                    elif r['status'] in ('需复核','模拟完成','异常分流') and not item['error']:item['status']='需复核'
                    elif r['status'] in ('中断','已取消') and not item['error']:item['status']=r['status']
                for item in items:
                    item['result']={k:v for step in item['steps'] for k,v in step['data'].items() if k in ('copy','voice','qa','prompts')}
                    notes=[item['error']]+['异常分流 '+step['title']+' · '+step['data'].get('errorMessage','') for step in item['steps'] if step['status']=='异常分流']
                    if any(x['status']=='模拟完成' for x in item['steps']):notes.append('包含模拟结果')
                    if '未上传主图' in item['result'].get('qa',''):notes.append('未提供主图')
                    if item['status']=='需复核':notes.append('请查看质检详情')
                    item['note']=item['error']=' · '.join(filter(None,notes))
                if op=='excel':return excel_io.write({'items':items})
                return batch_io.pack(items)
            raise ValueError('未知操作')
    def finish(self,c,jid,state,detail=''):
        c.execute('UPDATE jobs SET status=?,ended=?,detail=? WHERE id=?',(state,stamp(),detail,jid))
        c.execute("UPDATE stages SET status=?,end=? WHERE job=? AND status IN ('等待','待确认','运行中')",(state,stamp(),jid))
        self.keys.pop(jid,None)
    def dispatch(self):
        while True:
            try:
                with self.lock,closing(storage.connect()) as c,c:
                    row=broker.take(c)
                    if row and not c.execute("UPDATE jobs SET status='运行中',started=coalesce(started,?) WHERE id=? AND status='排队中'",(stamp(),row['id'])).rowcount:
                        row=None
                if not row:self.wake.wait(1);self.wake.clear();continue
                try:self.execute(row['id'],decode(row['snapshot']),row['workers'])
                except Exception as e:
                    with self.lock,closing(storage.connect()) as c,c:self.finish(c,row['id'],'失败',str(e)[:500])
            except Exception:
                import traceback
                traceback.print_exc();time.sleep(1)
    def execute(self,jid,s,workers):
        deps,order=check_graph(s)
        nodes={n['id']:n for n in s['nodes']}
        busy={};states={};outputs={};rows=s['rows']
        with closing(storage.connect()) as c:
            for r in c.execute('SELECT idx,node,status,outs FROM stages WHERE job=?',(jid,)):
                key=(r['idx'],r['node']);states[key]=r['status']
                if r['outs']:outputs[key]=decode(r['outs'])
        bindings={}
        def context(i,ident):
            seen=[];links={}
            def add(b):
                if b in links:return
                active=[]
                for a,port in deps[b]:
                    if states[i,a] in ('未命中','失败','阻塞','异常跳过'):continue
                    if states[i,a]=='异常分流':
                        if port!='error':continue
                    elif port=='error':continue
                    elif port and outputs[i,a]['data'].get('branch')!=port:continue
                    active.append(a);add(a)
                links[b]=active;seen.append(b)
            add(ident)
            if nodes[ident]['k']==21:
                bindings[i,ident]=[nodes[b] for b in links[ident] if nodes[b]['k']==22 and not nodes[b].get('pin')]
            if any(states[i,a]=='异常跳过' or (states[i,a]=='异常分流' and port!='error') for a,port in deps[ident]):
                return '异常跳过',{},[]
            if deps[ident] and not links[ident]:
                bad=any(states[i,a] in ('阻塞','失败') for a,_ in deps[ident])
                return ('阻塞' if bad else '未命中'),{},[]
            if any(states[i,a] in ('失败','阻塞') for a,_ in deps[ident]):return '阻塞',{},[]
            values={**s['base'],**rows[i]['row']};pictures=[];main=[]
            for a in seen:
                n=nodes[a];values.update(n.get('input',{}))
                base=values.copy()
                for dest,(src,field) in n.get('maps',{}).items():
                    if src=='@':
                        values[dest]=expressions.evaluate(field,base,{b:outputs[i,b]['data'] for b in seen[:seen.index(a)] if (i,b) in outputs})
                        continue
                    if src not in seen or field not in outputs.get((i,src),{}).get('data',{}):raise ValueError('映射失效 '+src+'.'+field)
                    values[dest]=outputs[i,src]['data'][field]
                values.update(s.get('patches',{}).get(str(i),{}).get(a,{}))
                if a==ident:break
                o=outputs[i,a];values.update(o['data'])
                if o.get('pics'):
                    if n['k']==4:pictures=o['pics']
                    else:
                        if n['k']==18 and n['opts']['reference']=='upstream':main=[]
                        main+=o['pics']
            return '',values,main or pictures
        handlers={e[0] for e in s['edges'] if len(e)==3 and e[2]=='error'}
        policy=s.get('policy',{})
        retries=max(0,min(5,int(policy.get('retries',0))))
        delay=max(1,min(60,int(policy.get('delay',2))))
        timeout=max(1,min(180,int(policy.get('timeout',180))))
        def timed(d,w):
            d['_timeout']=timeout
            if d['step']==17:d['timeout']=min(timeout,int(d['timeout']))
            return self.run(d,w)
        def worker(i,a,v,pics):
            runtime=dict(nodes[a],idx=i,project=s['project'],sku=str(rows[i]['row'].get('sku') or '').strip(),job=jid,tools=bindings.get((i,a),[]))
            if runtime['k']==23 and not runtime['sku'] and len(rows)>1:
                return '失败',{},'批量记忆需要 SKU',stamp()
            start=stamp()
            with closing(storage.connect()) as db,db:
                db.execute("UPDATE stages SET start=?,status='运行中',ins=? WHERE job=? AND idx=? AND node=?",(start,encode(v),jid,i,a))
            ctx=billing.scope.set((jid,i,a,str(rows[i]['row'].get('sku',i+1))))
            try:
                for num in range(1,retries+2):
                    try:
                        runtime["attempt"]=num
                        out,imgs,archive,label=perform(timed,runtime,v,rows[i].get('photo'),pics,({'vault':nodes[a]['credential']} if nodes[a].get('credential') else self.keys.get(jid,{}).get(a,'')),s.get('models',{}).get(a,{}))
                    except Exception as e:
                        err=str(e)[:700]
                        operations.attempt(jid,i,a,num,err)
                        if num<=retries and operations.transient(e):
                            for _ in range(delay*4):
                                time.sleep(.25)
                                with closing(storage.connect()) as db:
                                    if db.execute('SELECT status FROM jobs WHERE id=?',(jid,)).fetchone()[0]=='停止中':return '已取消',{},err,stamp()
                            continue
                        if a in handlers:return '异常分流',dict(data={'errorMessage':err,'errorNode':a},pics=[],file=None),err,stamp()
                        return '失败',{},err,stamp()
                    if num>1:operations.attempt(jid,i,a,num)
                    result=dict(data=out,pics=imgs,file=archive)
                    if runtime['k']==8:
                        result['reviewImage']=pics[0] if pics else ''
                    return label,result,'',stamp()
            finally:billing.scope.reset(ctx)
        # Alternate between products so that independent branches can start early.
        pending={(i,a):None for i in range(len(rows)) for a in order if states[i,a]=='等待'}
        with cf.ThreadPoolExecutor(max_workers=workers) as pool,closing(storage.connect()) as c:
            while True:
                with c:
                    for f in list(busy):
                        if not f.done():continue
                        i,a=busy.pop(f);state,out,err,end=f.result()
                        states[i,a]=state;outputs[i,a]=out
                        c.execute('UPDATE stages SET status=?,end=?,outs=?,err=? WHERE job=? AND idx=? AND node=?',(state,end,encode(out),err,jid,i,a))
                        if out:
                            item={'row':{'sku':rows[i]['row'].get('sku','')},'steps':[{'title':nodes[a]['title'],'data':out['data'],'pics':out['pics']}],'files':[out['file']] if out['file'] else []}
                            storage.capture(c,{'id':s['project'],'loopItems':[item]})
                cancelled=c.execute('SELECT status FROM jobs WHERE id=?',(jid,)).fetchone()[0]=='停止中'
                progressed=False
                if not cancelled:
                    for i,a in list(pending):
                        if len(busy)>=workers:break
                        if states[i,a]!='等待' or any(states[i,b] in ('等待','运行中','待确认') for b,_ in deps[a]):continue
                        pending.pop((i,a));progressed=True;err=''
                        try:state,v,pics=context(i,a)
                        except Exception as e:state,v,pics,err='失败',{},[],str(e)
                        if state=='失败' and a in handlers:state='异常分流';v={'errorMessage':err,'errorNode':a}
                        if not state and nodes[a]['k']==11:state='待确认'
                        if state:
                            states[i,a]=state
                            outputs[i,a]={'data':v if state in ('待确认','异常分流') else {}}
                            with c:c.execute('UPDATE stages SET status=?,start=?,end=?,ins=?,outs=?,err=? WHERE job=? AND idx=? AND node=?',(state,stamp(),None if state=='待确认' else stamp(),encode(v),encode(outputs[i,a]),err,jid,i,a))
                        else:
                            states[i,a]='运行中';busy[pool.submit(worker,i,a,v,pics)]=(i,a)
                if busy:cf.wait(busy,timeout=.35,return_when=cf.FIRST_COMPLETED);continue
                if progressed:continue
                with self.lock,c:
                    if c.execute('SELECT status FROM jobs WHERE id=?',(jid,)).fetchone()[0]=='停止中':self.finish(c,jid,'已取消')
                    elif '待确认' in states.values():c.execute("UPDATE jobs SET status='待确认' WHERE id=?",(jid,))
                    else:
                        failed=len({i for (i,a),v in states.items() if v=='失败'})
                        review=any(v in ('需复核','模拟完成','异常分流') for v in states.values())
                        self.finish(c,jid,'失败' if failed==len(rows) else '部分失败' if failed else '需复核' if review else '完成',f'{len(rows)} 件 · {failed} 件失败')
                return
PYQUEUE=None
INIT=threading.Lock()
def get(run):
    global PYQUEUE
    with INIT:
        if PYQUEUE is None:PYQUEUE=Queue(run)
        return PYQUEUE

