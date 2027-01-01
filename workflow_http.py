"""Small outbound HTTP client for the workflow editor."""
import secrets, base64, io, json, socket, http.client, ipaddress, re
from urllib.parse import urlsplit
from PIL import Image, ImageDraw, ImageFont

def send(url,method='GET',data=None,headers=None,timeout=30,limit=2_000_000,allow_local=True):
    if method not in ('GET','POST','PUT','PATCH','DELETE'):raise ValueError('不支持的请求方法')
    if re.search(r'[\s\\]',url):raise ValueError('URL 不可含空格或反斜线')
    u=urlsplit(url)
    if not u.hostname or u.username is not None or u.fragment:raise ValueError('请使用无凭证的完整 URL')
    local=allow_local and u.hostname in ('127.0.0.1','localhost') and u.scheme=='http'
    if not local and u.scheme!='https':raise ValueError('仅允许公网 HTTPS 或本机 HTTP')
    host='127.0.0.1' if local else u.hostname
    port=u.port or (80 if local else 443)
    if local and port==8766 and u.path not in ['/demo/product','/demo/images/generations']:raise ValueError('不能回调工作台管理接口')
    addr=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
    ips=[ipaddress.ip_address(t[4][0]) for t in addr]
    if not local and any(not ip.is_global or ip.is_multicast or getattr(ip,'ipv4_mapped',None) for ip in ips):raise ValueError('不允许内部地址')
    ip=str(sorted(ips,key=lambda v:v.version)[0])
    conn=(http.client.HTTPConnection if local else http.client.HTTPSConnection)(host,port,timeout=max(1,min(int(timeout),180)))
    conn._create_connection=lambda address,*args,**kwargs:socket.create_connection((ip,port),*args,**kwargs)
    try:
        body=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode() if data is not None else None
        h={'Accept':'application/json, text/plain, image/*',**(headers or {})}
        if body and not isinstance(data,bytes):h['Content-Type']='application/json; charset=utf-8'
        conn.request(method,(u.path or '/')+('?' + u.query if u.query else ''),body,h)
        r=conn.getresponse()
        if not 200<=r.status<300:raise ValueError(f'HTTP {r.status} · 请求未成功，不自动跟随跳转')
        content=r.read(limit+1)
        if len(content)>limit:raise ValueError('响应超过大小限制')
        return r.status,content
    finally:conn.close()

def http_node(d):
    headers=d.get('headers',{})
    if not isinstance(headers,dict):raise ValueError('请求头应为 JSON 对象')
    for k,v in headers.items():
        if not re.fullmatch(r'[a-zA-Z0-9_-]+',k) or k.lower() in ['host','connection','transfer-encoding','content-length','proxy-authorization','authorization','cookie','upgrade'] or not isinstance(v,str):raise ValueError('无效请求头，请通过临时令牌栏认证')
    if d.get('token'):headers['Authorization']='Bearer '+d['token']
    status,b=send(d['url'],d['method'],d.get('body'),headers,d.get('timeout',30))
    t=b.decode('utf-8-sig')
    if d.get('token'):t=t.replace(d['token'],'[REDACTED]')
    return {'status':status,'text':t}

def image_node(d):
    body={'model':d['model'],'prompt':d['prompt'],'n':1}
    if not body['prompt'].strip() or not body['model'].strip():raise ValueError('缺少图片提示词或模型名称')
    if d.get('size') in ('1024x1024','1536x1024','1024x1536'):body['size']=d['size']
    if d.get('format')=='b64_json':body['response_format']='b64_json'
    url=d['url'].rstrip('/')+'/images/generations'
    headers={'Authorization':'Bearer '+d['key']} if d.get('key') else {}
    _,b=send(url,'POST',body,headers,d.get('_timeout',180),32_000_000)
    return decode_response(b)

def decode_response(b):
    try:obj=json.loads(b)['data'][0]
    except (ValueError,IndexError,KeyError,TypeError):raise ValueError('图片接口未返回 data[0]')
    if obj.get('b64_json'):raw=base64.b64decode(obj['b64_json'],validate=True)
    elif obj.get('url'):_,raw=send(obj['url'],limit=24_000_000,timeout=60,allow_local=False)
    else:raise ValueError('缺少 b64_json 或图片 URL')
    with Image.open(io.BytesIO(raw),formats=['PNG','JPEG','WEBP']) as im:
        if im.width*im.height>16000000:raise ValueError('图片像素超限')
        f=io.BytesIO();im.convert('RGBA' if 'A' in im.getbands() else 'RGB').save(f,'PNG')
        return {'image':base64.b64encode(f.getvalue()).decode(),'size':f'{im.width}×{im.height}'}

def demo(data):
    prompt=data.get('prompt','')
    img=Image.new('RGB',(1024,1024),'#f1f2fc')
    pen=ImageDraw.Draw(img)
    for y,t,sz,col in [(98,'ECOMPILOT   /   LOCAL TEST',32,'#5349c0'),(340,'MOCK IMAGE',94,'#202843'),(520,prompt[:34],38,'#245c57'),(850,'Preview only  /  No model called',32,'#5349c0')]:
        pen.text((80,y),t,font=ImageFont.truetype('arial.ttf',sz),fill=col)
    f=io.BytesIO();img.save(f,format='PNG')
    return {'data':[{'b64_json':base64.b64encode(f.getvalue()).decode()}]}


def profile_models(d):
    h={'Authorization':'Bearer '+d['key']} if d.get('key') else {}
    _,b=send(d['url'].rstrip('/')+'/models',headers=h,timeout=12)
    rows=json.loads(b).get('data',[])
    return [str(x['id']) for x in rows if isinstance(x,dict) and 'id' in x]

def edit_node(d):
    raw=base64.b64decode(d['photo'],validate=True)
    if len(raw)>20_000_000:raise ValueError('参考图大于 20 MB')
    with Image.open(io.BytesIO(raw),formats=['JPEG','PNG','WEBP']) as img:
        if img.width*img.height>16000000:raise ValueError('参考图像素超限')
        kind=img.format.lower()
        img.verify()
    if d.get('demo'):
        card=demo({'prompt':'REFERENCE TEST / '+d['prompt']})
        return decode_response(json.dumps(card))
    fields={'model':d['model'],'prompt':d['prompt'],'n':'1'}
    if not fields['model'].strip() or not fields['prompt'].strip():raise ValueError('缺少模型或编辑指令')
    if d.get('size') in ('1024x1024','1536x1024','1024x1536'):fields['size']=d['size']
    if d.get('format')=='b64_json':fields['response_format']='b64_json'
    boundary='EcomPilot'+secrets.token_hex(20)
    chunks=[]
    for k,v in fields.items():
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    chunks.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="reference.{kind}"\r\nContent-Type: image/{kind}\r\n\r\n'.encode(),raw,f'\r\n--{boundary}--\r\n'.encode()])
    h={'Content-Type':'multipart/form-data; boundary='+boundary}
    if d.get('key'):h['Authorization']='Bearer '+d['key']
    _,b=send(d['url'].rstrip('/')+'/images/edits','POST',b''.join(chunks),h,d.get('_timeout',180),32000000)
    return decode_response(b)
