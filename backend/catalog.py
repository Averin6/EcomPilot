"""Shared catalog service. Never expose the workflow document or trust client state."""
import math
import uuid
from contextlib import closing
import storage
from .identity import Problem

TEXT={'sku':70,'name':180,'spec':12000}
NUMBERS={'cost','price','fee','tax','ad','returns','acos'}
FIELDS=set(TEXT)|NUMBERS|{'archived'}


def read(pid):
    result=storage.api(dict(op='get',id=pid))
    if not result:
        raise Problem(404,'商品不存在')
    return result


def summary(result):
    doc=result['doc']
    return {k:doc[k] for k in FIELDS if k in doc} | dict(id=doc['id'],version=result['version'])


def save(pid,data):
    if set(data)-FIELDS-{'version'} or not data.keys() & FIELDS:
        raise Problem(422,'商品字段不完整或存在未知字段')
    if pid:
        previous=read(pid)
        doc=previous['doc']
        version=data.get('version')
        if type(version)!=int or version!=previous['version']:
            raise Problem(409,'商品已更新，请刷新后重试')
        if doc.get('loopItems') and set(data)-{'version','archived'}:
            raise Problem(422,'批次项目仅支持归档操作')
    else:
        version=0
        doc=dict(id=uuid.uuid4().hex,fee=14,tax=0,returns=2,ad=5,acos=25,demo=False,
                 pics=[],state={},logs=[],sources={})
    for key in data.keys() & FIELDS:
        v=data[key]
        if key in TEXT:
            if not isinstance(v,str) or not v.strip() or len(v)>TEXT[key]:
                raise Problem(422,'请检查 '+key+' 的内容及长度')
            v=v.strip()
        elif key in NUMBERS:
            if (type(v) not in (float,int) or not math.isfinite(v) or v<0 or
                (key=='price' and not v) or (key not in ('price','cost') and v>100)):
                raise Problem(422,'无效的数值 '+key)
        elif not isinstance(v,bool):
            raise Problem(422,'归档状态应为布尔值')
        doc[key]=v
    if not pid and not (set(TEXT) | {'cost','price'}).issubset(data):
        raise Problem(422,'请填写 SKU、名称、规格、售价及成本')
    if set(data)-{'version','archived'}:
        doc['approved']=False
        doc['state']={k:'待更新' for k in doc.get('state',{})}
    try:
        version=storage.api(dict(op='put',doc=doc,version=version,unique_sku='sku' in data))
    except ValueError as exc:
        raise Problem(409,str(exc)) from None
    return summary(dict(doc=doc,version=version))


def asset(pid,aid,op,thumb=False):
    with closing(storage.connect()) as c:
        if not c.execute("""SELECT 1 FROM assets WHERE project=? AND id=?
                         AND kind IN ('original','image')""",(pid,aid)).fetchone():
            raise Problem(404,'图片不存在')
    return storage.api(dict(op=op,id=aid,thumb=thumb))
