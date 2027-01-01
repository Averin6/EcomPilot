"""Single-product evidence and reproducible local listing workshop."""
import base64, hashlib
from pathlib import Path
from contextlib import closing
import jobs, storage, quality

ART={v:hashlib.sha256(Path('cases/bag-'+v+'.jpg').read_bytes()).hexdigest() for v in 'ab'}
PID='case-br-bol12'
BAG=dict(id=PID,name='Bolsa Térmica Verde 12 L',sku='BOL-12-GR',
         spec='Capacidade: 12 L\nCor: Verde\nFechamento: Zíper\nBolso lateral: Tela',
         cost='48',price='129.90',fee='18',returns='2',tax='6',ad='5',acos='25',demo=False)
COPY={
'A':"""Bolsa Térmica 12 L Verde com Zíper e Bolso Lateral

Capacidade de 12 L para organizar a marmita e os lanches. O compartimento principal tem fechamento com zíper e duas alças para levar na mão.

O bolso lateral em tela deixa pequenos itens à vista. Confira o formato da sua marmita antes da compra.""",
'B':"""Bolsa Térmica Verde 12 L para Levar a Marmita ao Trabalho

Sai cedo de casa? Separe o almoço e o lanche da tarde na mesma bolsa. Feche o zíper, pegue pelas alças e siga para o escritório.

Na hora do intervalo, encontre os guardanapos no bolso lateral sem abrir a bolsa. Capacidade de 12 L. Alimentos e recipientes não inclusos."""}

def photo(v):
    return base64.b64encode(Path('cases/bag-'+v.lower()+'.jpg').read_bytes()).decode()

def example():
    return dict(BAG,photo=photo('A'),pics=[],state={},logs=[],sources={})

def is_bag(p):
    return all(str(p.get(k))==str(v) for k,v in BAG.items())

def request(v):
    scene='白底参数' if v=='A' else '办公室通勤'
    nodes=[dict(id=i,k=k,title=t) for i,k,t in [
        ('item',0,'案例商品'),('price',2,'利润测算'),('listing',10,'预设葡语文案'),
        ('art',17,'预制 AI 图'),('voice',5,'离线配音稿'),('check',8,'上架质检'),('pack',9,'导出素材包')]]
    nodes[2]['input']={'copy':COPY[v]}
    nodes[3].update(pin=True,images=[photo(v)],output=dict(imagePrompt=scene+' · 绿色保温包，米色手柄，保留侧网袋',imageSource='预制 AI 图'))
    s=dict(title='巴西保温包 '+v+' · '+scene,project=PID,nodes=nodes,
           edges=[['item','price'],['price','listing'],['listing','voice'],['item','art'],['voice','check'],['art','check'],['check','pack']],
           base={k:BAG[k] for k in ('fee','returns','ad','tax','acos','demo')},
           rows=[dict(row={k:BAG[k] for k in ('sku','price','cost','spec','name')},photo='')])
    return dict(op='submit',snapshot=s,workers=3)

def api(d,q):
    pid=d['project']
    op=d['op']
    found=storage.api(dict(op='get',id=pid))
    if not found and pid!=PID:raise ValueError('商品不存在')
    p=found['doc'] if found else BAG
    demo=pid==PID and is_bag(p)
    if op=='run':
        if not demo or d['variant'] not in COPY:raise ValueError('案例资料有变更，请使用工作台')
        storage.api(dict(op='migrate',doc=example()))
        return q.api(request(d['variant']))
    with closing(storage.connect()) as c:
        sql="""SELECT j.id,j.title,j.created,j.ended,j.status,(SELECT count(*) FROM meter WHERE job=j.id) calls
               FROM jobs j WHERE j.project=? AND NOT EXISTS(SELECT 1 FROM stages WHERE job=j.id AND idx>0)"""
        if op=='overview':
            images=[dict(r) for r in c.execute("""SELECT a.id,a.title,a.kind,a.fav,f.ext,a.digest FROM assets a JOIN files f USING(digest)
                WHERE a.project=? AND a.kind IN ('original','image') ORDER BY a.fav DESC,a.id DESC""",(pid,))]
            unique={}
            for x in images:unique.setdefault(x['digest'],x)
            return dict(readiness=quality.ready(dict(p,photo=bool(p.get('photo') or unique or demo))),art=ART,product={k:p.get(k) for k in BAG},saved=bool(found),demo=demo,images=list(unique.values()),
                        runs=[dict(r) for r in c.execute(sql+' ORDER BY created DESC',(pid,))])
        if op=='result' and c.execute(sql+' AND j.id=? AND j.ended IS NOT NULL',(pid,d['job'])).fetchone():
            snap=jobs.decode(c.execute('SELECT snapshot FROM jobs WHERE id=?',(d['job'],)).fetchone()[0])
            fields={**snap.get('base',{}),**snap['rows'][0]['row']}
            out={}
            for row in c.execute('SELECT outs FROM stages WHERE job=? ORDER BY rowid',(d['job'],)):
                val=jobs.decode(row[0])
                for k in ('copy','voice','board','pricing','qa','prompts','imagePrompt','imageSource','agentResult','aiText'):
                    if val.get('data',{}).get(k):out[k]=val['data'][k]
                if val.get('pics'):out['picture']=val['pics'][0]
                if val.get('file'):out['packed']=True
            out['quality']=quality.ready(fields,out)
            return out
    raise ValueError('找不到对应的单品结果')


