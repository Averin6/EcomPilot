"""Append-only decisions scoped to a completed quality stage."""
import base64, io, tempfile
from contextlib import closing
from pathlib import Path
from PIL import Image, ImageOps
import jobs, storage
from .engine import execute_step
from .identity import Problem

TRANSITIONS={'待复核':{'accept':'复核通过','reject':'驳回修改'},
             '驳回修改':{'recheck':'待复核'},'复核通过':{}}
LABEL={'accept':'复核通过','reject':'驳回修改','recheck':'重新质检'}

def picture(raw):
    if not isinstance(raw,str) or len(raw)>11200000:
        raise Problem(422,'请选择 8 MB 以内的图片')
    try:
        with Image.open(io.BytesIO(base64.b64decode(raw,validate=True)),formats=['PNG','JPEG']) as im:
            if im.width*im.height>16000000:
                raise Problem(422,'图片超过 1600 万像素')
            buf=io.BytesIO()
            ImageOps.exif_transpose(im).convert('RGB').save(buf,'JPEG',quality=95)
            return base64.b64encode(buf.getvalue()).decode()
    except (OSError,Image.DecompressionBombError) as e:
        raise Problem(422,'图片无法读取') from e

def api(d,actor):
    key=(d.get('id'),d.get('idx'),d.get('node'))
    if not isinstance(key[0],str) or type(key[1])!=int or not isinstance(key[2],str):
        raise Problem(422,'请选择质检节点')
    with closing(storage.connect()) as c,c:
        row=c.execute("""SELECT s.ins,s.outs,j.snapshot FROM stages s JOIN jobs j ON j.id=s.job
          WHERE s.job=? AND s.idx=? AND s.node=? AND s.status='需复核' AND j.ended IS NOT NULL""",key).fetchone()
        if not row or not any(n['id']==key[2] and n['k']==8 for n in jobs.decode(row['snapshot'])['nodes']):
            raise Problem(422,'没有可审核的质检结果')
        original=jobs.decode(row['outs'])
        inputs=jobs.decode(row['ins'])
        revision=dict(copy=inputs['copy'],voice=inputs['voice'],qa=original['data']['qa'],image=original.get('reviewImage',''))
        if 'reviewImage' not in original:
            # Legacy runs only kept image data on the producer stage.
            images=[jobs.decode(x[0]).get('pics') for x in c.execute(
                'SELECT outs FROM stages WHERE job=? AND idx=?',key[:2])]
            groups=[x for x in images if x]
            if len(groups)==1 and '未上传主图' not in revision['qa']:
                revision['image']=groups[0][0]
        log=[]
        for event in c.execute('SELECT payload FROM review_events WHERE job=? AND idx=? AND node=? ORDER BY seq',key):
            entry=jobs.decode(event[0])
            if 'revision' in entry:
                revision=entry.pop('revision')
                entry['report']=revision['qa']
            log.append(entry)
        state=log[-1]['state'] if log else '待复核'
        action=d.get('decision','read')
        if action=='read':
            return dict(state=state,log=log,original=original['data']['qa'],**revision)
        if type(d.get('version'))!=int or d['version']!=len(log):
            raise Problem(409,'审核记录已更新，请关闭并重新打开')
        if action=='download' and state=='复核通过':
            with tempfile.TemporaryDirectory() as tmp:
                return execute_step({**inputs,'step':10,'demo':inputs.get('demo',False),
                    'copy':revision['copy'],'voice':revision['voice'],'qa':revision['qa'],
                    'pics':[revision['image']] if revision['image'] else []},Path(tmp))
        if not isinstance(action,str) or action not in TRANSITIONS[state]:
            raise Problem(422,'当前审核状态不允许此操作')
        note=d.get('note','')
        if not isinstance(note,str) or not note.strip() or len(note)>500:
            raise Problem(422,'请填写 1 至 500 字审核意见或修改说明')
        event=dict(actor=actor,action=LABEL[action],state=TRANSITIONS[state][action],note=note.strip())
        if action=='accept' and '❌' in revision['qa']:
            raise Problem(422,'仍有未通过项，请先驳回修改并重新质检')
        if action=='recheck':
            for field in ('copy','voice'):
                v=d.get(field)
                if not isinstance(v,str) or not v.strip() or len(v)>12000:
                    raise Problem(422,'文案和配音稿各需 1 至 12000 字')
                revision[field]=v.strip()
            if d.get('image'):
                revision['image']=picture(d['image'])
            with tempfile.TemporaryDirectory() as tmp:
                revision['qa']=execute_step({**inputs,'step':8,'copy':revision['copy'],
                    'voice':revision['voice'],'pics':[revision['image']] if revision['image'] else []},Path(tmp))
            event['revision']=revision
        event['time']=jobs.stamp()
        # The unique sequence rejects two decisions on the same revision.
        cur=c.execute('INSERT OR IGNORE INTO review_events VALUES(?,?,?,?,?,?)',
                      (*key,len(log)+1,event["state"],jobs.encode(event)))
        if cur.rowcount!=1:
            raise Problem(409,'审核记录已更新，请重新打开')
        return event['state']
