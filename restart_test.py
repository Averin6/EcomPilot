import app,jobs,storage,sys,tempfile,threading,time,subprocess
from pathlib import Path
if len(sys.argv)==1:
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run([sys.executable,__file__,folder,'start'],check=True)
        subprocess.run([sys.executable,__file__,folder,'recover'],check=True)
    print('restart OK')
else:
    storage.ROOT=Path(sys.argv[1])
    event=threading.Event()
    def wait_for_shutdown(d,w):
        event.set();time.sleep(1);return 'example'
    q=jobs.get(wait_for_shutdown if sys.argv[2]=='start' else app.run)
    if sys.argv[2]=='start':
        def submit(title,k,external=False):
            s=dict(project='test',title=title,base={},nodes=[dict(id='x',k=k,title='test')],rows=[dict(row={'name':'demo','spec':'A','price':2199,'cost':935,'fee':14})],edges=[])
            q.api(dict(op='submit',snapshot=s,workers=1,external=external))
        submit('was running',2)
        assert event.wait(3)
        submit('local',0)
        submit('online',0,True)
        import automation
        t=automation.now()
        assert automation.advance(t,'interval',1,t+130000)==t+180000
        for kind,days in [('daily',1),('weekly',7)]:
            assert automation.advance(t,kind,60,t)==t+days*86400000
        s=dict(project='test',title='scheduled',base={},nodes=[dict(id='x',k=0,title='test')],rows=[dict(row={'name':'demo'})],edges=[])
        for external in (False,True):
            q.api(dict(op='timer_add',snapshot=s,frequency='daily',workers=1,external=external,due=t+60000))
        sys.stdout.flush()
        import os
        os._exit(0)
    else:
        for _ in range(50):
            states={v['title']:v['status'] for v in q.api(dict(op='list'))}
            if states['local']=='完成':break
            time.sleep(.1)
        timers=q.api(dict(op='timers'))
        assert {r['external']:r['enabled'] for r in timers}=={0:1,1:-1}
        for r in timers:
            args=dict(timer=r['id'])
            q.api(dict(op='timer_pause',**args))
            q.api(dict(op='timer_resume',**args))
            q.api(dict(op='timer_delete',**args))
        assert not q.api(dict(op='timers'))
        import billing
        q.api(dict(op='price',model='test',pimg=.05))
        for data in [dict(step=18,model='test'),dict(step=19,model='test',demo=True),dict(step=14,lm='test')]:
            billing.record(data,lambda d,w:'ok',None)
        totals=q.api(dict(op='costs'))['totals']
        assert totals['calls']==2 and totals['pics']==1 and totals['unknown']==1 and totals['usd']==.05
        print(states)
        assert states=={'was running':'中断','local':'完成','online':'中断'}
