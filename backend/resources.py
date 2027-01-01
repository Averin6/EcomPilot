"""Resource registry shared by dispatch, role checks, and the OpenAPI contract."""
import re
from urllib.parse import unquote
import dashboard
import jobs
import storage
import product_view
from . import catalog, identity as auth
from .identity import Problem

ROUTES=[]
READ=('admin','operator','viewer')
WRITE=('admin','operator')
ADMIN=('admin',)
PUBLIC=()
LOGIN='username! password!'
def route(method,path,roles,summary,fields='',status=200):
    def register(fn):
        keys=re.findall(r'{(\w+)}',path)
        pattern=re.compile(re.sub(r'{\w+}',r'([^/]+)',path))
        ROUTES.append((method,path,roles,summary,fields,status,fn,keys,pattern))
        return fn
    return register


def dispatch(ctx,method,path):
    exists=False
    for verb,url,roles,summary,fields,status,fn,keys,pattern in ROUTES:
        match=pattern.fullmatch(path)
        if not match:
            continue
        exists=True
        if method!=verb:
            continue
        ctx.action=summary.split('，')[0]
        ctx.export=fn is archive
        ctx.target=match.groups()[-1] if keys else ''
        if roles:
            ctx.user,ctx.jti=auth.authenticate(ctx.token())
            if ctx.user['role'] not in roles:
                raise Problem(403,'当前角色无操作权限')
        payload=ctx.body({upload:70_000_000, submit:200_000_000}.get(fn,128_000)) if method in ('POST','PATCH','PUT') else {}
        names=fields.split()
        if set(payload)-{k.rstrip('!') for k in names} or any(k[:-1] not in payload for k in names if k.endswith('!')):
            raise Problem(422,'请求字段不符合接口定义')
        result=fn(ctx,payload,**dict(zip(keys,map(unquote,match.groups()))))
        if fn in (session,bootstrap):
            ctx.user=result
        if fn is issue:
            ctx.user=result['user']
        if fn in (add,create):
            ctx.target=result['id']
        if fn in (submit,execute):
            ctx.target=result
        if fn is start and result:
            ctx.target=result[0]['id']
        return status,result
    raise Problem(405 if exists else 404,'方法不支持' if exists else '接口不存在')


@route('GET','/setup',PUBLIC,'检查是否已设置管理员')
def setup(ctx,d):
    return dict(initialized=auth.initialized())


@route('POST','/setup',PUBLIC,'仅首次创建管理员并登录',LOGIN,201)
def bootstrap(ctx,d):
    auth.create(d,True)
    return session(ctx,d)


@route('POST','/sessions',PUBLIC,'网页登录，写入 HttpOnly Cookie',LOGIN,201)
def session(ctx,d):
    user,ctx.new_token=auth.login(d)
    return user


@route('POST','/tokens',PUBLIC,'为 API 客户端签发 Bearer JWT',LOGIN,201)
def issue(ctx,d):
    user,token=auth.login(d)
    return dict(access_token=token,token_type='Bearer',expires_in=auth.LIFETIME,user=user)


@route('GET','/me',READ,'当前用户及角色')
def me(ctx,d):
    return ctx.user


@route('DELETE','/sessions/current',READ,'撤销当前会话')
def logout(ctx,d):
    auth.logout(ctx.jti)
    ctx.new_token=''
    return True


@route('PUT','/me/password',READ,'更换密码并注销本人所有会话','current! password!')
def change(ctx,d):
    auth.change_password(ctx.user,d)
    ctx.new_token=''
    return True


@route('GET','/users',ADMIN,'列出工作空间成员')
def users(ctx,d):
    return auth.accounts()


@route('POST','/users',ADMIN,'创建成员',LOGIN+' role!',201)
def add(ctx,d):
    return auth.create(d)


@route('PATCH','/users/{uid}',ADMIN,'更改角色或启停账号，撤销该成员会话','role active')
def edit(ctx,d,uid):
    return auth.update(ctx.user,uid,d)


@route('GET','/products',READ,'商品目录及版本号')
def products(ctx,d):
    return storage.api(dict(op='catalog'))


@route('GET','/products/{pid}',READ,'单品基础资料')
def product(ctx,d,pid):
    return catalog.summary(catalog.read(pid))


@route('POST','/products',WRITE,'创建商品','name! sku! spec! price! cost! fee tax returns ad acos',201)
def create(ctx,d):
    return catalog.save(None,d)


@route('PATCH','/products/{pid}',WRITE,'编辑商品或归档，需携带当前版本号','version! name sku spec price cost fee tax returns ad acos archived')
def save(ctx,d,pid):
    return catalog.save(pid,d)


def view(ctx,pid,op,**kw):
    return product_view.api(dict(op=op,project=pid,**kw),ctx.queue())


@route('GET','/products/{pid}/overview',READ,'商品图片、预评分与执行记录')
def overview(ctx,d,pid):
    return view(ctx,pid,'overview')


@route('GET','/products/{pid}/results/{jid}',READ,'单品执行产出、质量得分与建议')
def result(ctx,d,pid,jid):
    return view(ctx,pid,'result',job=jid)


@route('GET','/products/{pid}/images/{aid}',READ,'读取图片 Base64，可用 thumb=1 取缩略图')
def image(ctx,d,pid,aid):
    return catalog.asset(pid,aid,'file',ctx.query.get('thumb')=='1')


@route('POST','/products/{pid}/images',WRITE,'上传商品图片，data 为纯 Base64','title! data!',201)
def upload(ctx,d,pid):
    doc=catalog.read(pid)['doc']
    if not isinstance(d['title'],str) or not 1<=len(d['title'])<=255 or not isinstance(d['data'],str):
        raise Problem(422,'请检查图片名称和内容')
    return storage.api(dict(op='upload',project=pid,sku=doc.get('sku',''),ext='jpg',**d))


@route('POST','/products/{pid}/images/{aid}/toggle-favorite',WRITE,'切换图片收藏')
def favorite(ctx,d,pid,aid):
    return catalog.asset(pid,aid,'favorite')


@route('GET','/dashboard',READ,'按本机自然日统计运营数据')
def metrics(ctx,d):
    return dashboard.api(dict(op='dashboard',days=ctx.query.get('days','7')),ctx.queue())


@route('POST','/demos',WRITE,'提交 A/B 两版离线演示或返回进行中的任务',status=202)
def start(ctx,d):
    return dashboard.launch(ctx.queue())


@route('GET','/demos/{first}/{second}',READ,'获取两版执行进度')
def progress(ctx,d,first,second):
    return dashboard.api(dict(op='progress',pair=[first,second]),ctx.queue())


@route('POST','/products/{pid}/runs',WRITE,'执行保温包预设方案 A 或 B','variant!',202)
def execute(ctx,d,pid):
    if d['variant'] not in ('A','B'):
        raise Problem(422,'请选择 A 或 B')
    return view(ctx,pid,'run',variant=d['variant'])


@route('POST','/jobs',ADMIN,'提交工作流快照，返回任务 ID','snapshot! workers! external! secrets',202)
def submit(ctx,d):
    snap=d['snapshot']
    if (type(d['workers'])!=int or not 1<=d['workers']<=6 or type(d['external'])!=bool
            or not isinstance(d.get('secrets',{}),dict) or not isinstance(snap,dict)):
        raise Problem(422,'请检查工作流、并发数与外部调用标记')
    if (not all(isinstance(snap.get(k),list) for k in ['nodes','edges','rows'])
            or not isinstance(snap.get('base'),dict)
            or not all(isinstance(snap.get(k),str) and snap[k] for k in ['project','title'])
            or not all(isinstance(r,dict) and isinstance(r.get('row'),dict) for r in snap['rows'])
            or not all(isinstance(n,dict) and isinstance(n.get('id'),str) and isinstance(n.get('title'),str) for n in snap['nodes'])):
        raise Problem(422,'工作流缺少项目、标题、节点、连线或商品行')
    try:
        jobs.check_graph(snap)
    except (TypeError,KeyError,ValueError):
        raise Problem(422,'请检查节点类型、连线、商品行与循环依赖') from None
    return ctx.queue().api(dict(op='submit',**d))


@route('GET','/jobs',READ,'最近 300 条任务摘要')
def tasks(ctx,d):
    return [{k:r[k] for k in ('id','project','title','status','created','ended','total','done')}
            for r in ctx.queue().api(dict(op='list'))]


@route('GET','/jobs/{jid}',READ,'节点进度与耗时')
def details(ctx,d,jid):
    rows=ctx.queue().api(dict(op='detail',id=jid))
    return [{k:r[k] for k in ('idx','node','title','status','start','end')} for r in rows]


@route('GET','/jobs/{jid}/archive',WRITE,'下载任务 ZIP，返回 Base64')
def archive(ctx,d,jid):
    return ctx.queue().api(dict(op='zip',id=jid))


@route('POST','/jobs/{jid}/cancel',ADMIN,'停止任务',status=202)
def cancel(ctx,d,jid):
    return ctx.queue().api(dict(op='cancel',id=jid))


@route('GET','/audit',ADMIN,'查询操作审计日志')
def audit_list(ctx,d):
    from .audit import page
    return page(ctx.query)


@route('GET','/system',READ,'存储和队列运行模式')
def system(ctx,d):
    from . import database, broker
    return dict(database=database.MODE,redis=broker.status())


@route('GET','/openapi.json',READ,'获取 OpenAPI 3.1 定义')
def spec(ctx,d):
    return contract()


def schema(k):
    if k=='workers':
        return dict(type='integer',minimum=1,maximum=6)
    if k=='external':
        return dict(type='boolean')
    if k=='secrets':
        return dict(type='object',writeOnly=True,description='临时凭证映射，凭证不要写入 snapshot')
    if k=='snapshot':
        return dict(type='object',required=['title','project','base','rows','nodes','edges'],
                    properties=dict(title=dict(type='string'),project=dict(type='string'),base=dict(type='object'),
                        rows=dict(type='array',items=dict(type='object',required=['row'])),
                        nodes=dict(type='array',items=dict(type='object',required=['id','k','title'])),
                        edges=dict(type='array',items=dict(type='array',items=dict(type='string')))))
    if k in catalog.NUMBERS:
        return dict(type='number',minimum=0)
    if k=='version':
        return dict(type='integer',minimum=1)
    if k in ('active','archived'):
        return dict(type='boolean')
    if k=='role':
        return dict(type='string',enum=list(auth.ROLES))
    if k=='variant':
        return dict(type='string',enum=['A','B'])
    if k in ('current','password'):
        return dict(type='string',format='password',minLength=12,maxLength=128)
    if k=='username':
        return dict(type='string',pattern='^[A-Za-z0-9_.-]{3,40}$')
    return dict(type='string')


def payload_schema(fn):
    def obj(**props):
        return dict(type='object',properties=props)
    def array(item):
        return dict(type='array',items=item)
    text,number,flag=dict(type='string'),dict(type='integer'),dict(type='boolean')
    account=obj(id=text,username=text,role=schema('role'),active=flag,created=number)
    item=obj(id=text,sku=text,name=text,version=number,spec=text)
    step=obj(title=text,status=text,end={'type':['integer','null']})
    job=obj(id=text,title=text,status=text,ended={'type':['integer','null']})
    if fn in (bootstrap,session,me,add,edit):
        return account
    if fn in (product,create,save):
        return item
    if fn in (start,progress):
        return array(obj(id=text,status=text,title=text,steps=array(step)))
    return {
        audit_list:obj(rows=array(obj()), next={"type":["integer","null"]}),system:obj(database=text,redis=text),setup:obj(initialized=flag),users:array(account),products:array(item),
        issue:obj(access_token=text,token_type=text,expires_in=number,user=account),
        image:dict(type='string',contentEncoding='base64'),
        archive:dict(type='string',contentEncoding='base64',contentMediaType='application/zip'),
        execute:text,submit:text,cancel:flag,logout:flag,change:flag,favorite:flag,upload:flag,
        overview:obj(product=item,runs=array(job),images=array(obj()),readiness=obj()),
        result:obj(quality=obj(total=number,sections=array(obj()),tips=array(obj())),packed=flag),
        tasks:array(job),details:array(step),
        metrics:obj(days=array(text),rows=array(job),cost=dict(type='number'),calls=number,unknown=number)
    }[fn]


def contract():
    paths={}
    error={'description':'请求失败，见 error 字段和 HTTP 状态码',
           'content':{'application/json':{'schema':{'type':'object','properties':{'error':{'type':'string'},'code':{'type':'string'},'request_id':{'type':'string'},'status':{'type':'integer'}}}}}}
    for verb,url,roles,summary,fields,status,fn,keys,_ in ROUTES:
        params=[{'name':k,'in':'path','required':True,'schema':{'type':'string'}} for k in keys]
        if fn is audit_list:
            params.extend({'name':k,'in':'query','schema':{'type':'integer' if k=='before' else 'string'}} for k in ('actor','trace','state','before'))
        if fn in (metrics,image):
            params.append({'name':'days' if fn is metrics else 'thumb','in':'query',
                'schema':{'type':'integer','enum':[7,14,30] if fn is metrics else [0,1]}})
        response={'type':'object','properties':{'data':payload_schema(fn)}} if fn is not spec else {'type':'object'}
        item={'operationId':fn.__name__,'summary':summary,'x-roles':list(roles),'parameters':params,
              'security':[{'bearer':[]},{'session':[]}] if roles else [],
              'responses':{str(status):{'description':'成功','content':{'application/json':{'schema':response}}},
                           'default':error}}
        if fields:
            props={k.rstrip('!'):schema(k.rstrip('!')) for k in fields.split()}
            required=[k[:-1] for k in fields.split() if k.endswith('!')]
            item['requestBody']={'required':True,'content':{'application/json':{'schema':{
                'type':'object','additionalProperties':False,'required':required,'properties':props}}}}
        paths.setdefault(url,{})[verb.lower()]=item
    return {'openapi':'3.1.0','info':{'title':'EcomPilot','version':'1.0.0'},
            'servers':[{'url':'/api/v1'}],'paths':paths,'components':{'securitySchemes':{
            'bearer':{'type':'http','scheme':'bearer','bearerFormat':'JWT'},
            'session':{'type':'apiKey','name':auth.COOKIE,'in':'cookie'}}}}
