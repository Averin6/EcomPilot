"""Record metadata only. Never persist requests, credentials or exception messages."""
import re
import time
from . import identity

CODES={400:'BAD_REQUEST',401:'UNAUTHENTICATED',403:'FORBIDDEN',404:'NOT_FOUND',
       405:'METHOD_NOT_ALLOWED',409:'CONFLICT',413:'TOO_LARGE',415:'MEDIA_TYPE',
       422:'INVALID_INPUT',429:'RATE_LIMIT',500:'INTERNAL_ERROR',503:'UNAVAILABLE'}

def record(ctx,status):
    actor=getattr(ctx,'user',{})
    action=getattr(ctx,'action','未匹配接口')
    if status<400 and (ctx.command=='GET' and not getattr(ctx,'export',False)
                       or getattr(ctx,'skip_audit',False)):
        return
    target=getattr(ctx,'target','')
    if not re.fullmatch('[a-f0-9-]{32,36}|case-br-bol12',str(target)):
        target=''
    with identity.db() as c:
        c.execute("""INSERT INTO audit_events
            (stamp,trace,actor,role,action,target,method,status,elapsed)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (int(time.time()*1000),ctx.trace,actor.get('username','匿名'),actor.get('role',''),
             action[:160],target,ctx.command,status,int((time.monotonic()-ctx.started)*1000)))


def page(q):
    where=[]
    args=[]
    for key in ('actor','trace'):
        if q.get(key):
            where.append(key+'=?')
            args.append(q[key][:64])
    state=q.get('state','')
    if state:
        where.append({'ok':'status<400','denied':'status IN (401,403)','error':'status>=400'}[state])
    if q.get('before'):
        where.append('id<?')
        args.append(int(q['before']))
    sql='SELECT * FROM audit_events'+(' WHERE '+' AND '.join(where) if where else '')
    with identity.db() as c:
        rows=[dict(r) for r in c.execute(sql+' ORDER BY id DESC LIMIT 21',args)]
    return dict(rows=rows[:20],next=rows[19]['id'] if len(rows)>20 else None)
