"""Loopback HTTP adapter, shared by the desktop launcher and isolated browser tests."""
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl, quote
import os
import json
import tempfile
import time, uuid, logging
from . import audit
import jobs, operations, workflow_http
from . import identity, resources
from .identity import Problem
from .engine import agent, run

PAGES={'/':'studio','/product':'product','/showcase':'showcase','/products':'products',
       '/monitor':'monitor','/live':'live','/history':'history','/account':'account',
       '/docs':'docs','/runs':'runs'}
PAGES['/audit']='audit'
ADMIN_PAGES={'/audit','/','/live','/history','/monitor'}
IMAGES=('/cases/bag-a.jpg','/cases/bag-b.jpg')
SAMPLES={'/sample1':'sample_patinete_eletrico.csv','/sample6':'sample-ad-report.csv','/sample7':'sample-reviews.csv'}


class Handler(BaseHTTPRequestHandler):
    server_version='EcomPilot'
    sys_version=''
    new_token=None

    def log_request(self,code='-',size='-'):
        # Avoid logging hook ids, query strings and credentials.
        self.log_message('%s %s %s',getattr(self,'command','-'),getattr(self,'action','page'),code)

    def queue(self):
        return jobs.get(run)

    def token(self):
        if 'Authorization' in self.headers:
            scheme,_,token=self.headers['Authorization'].partition(' ')
            return token if scheme.lower()=='bearer' else ''
        try:
            c=SimpleCookie(self.headers.get('Cookie',''))
            return c[identity.COOKIE].value if identity.COOKIE in c else ''
        except CookieError:
            return ''

    def send_response(self,status,message=None):
        super().send_response(status,message)
        if hasattr(self,'trace'):
            self.send_header('X-Request-ID',self.trace)
            try:
                audit.record(self,status)
            except Exception as exc:
                logging.error('audit unavailable %s %s',self.trace,type(exc).__name__)

    def send_error(self,code,message=None,explain=None):
        if not hasattr(self,'trace'):
            return super().send_error(code,message,explain)
        self.failure(code,'请求未通过验证' if code<500 else '服务暂时不可用')

    def failure(self,status,message):
        value=dict(error=message,status=status,code=audit.CODES.get(status,'HTTP_ERROR'),request_id=self.trace)
        self.reply(status,json.dumps(value).encode())

    def reply(self,status,content=b'',mime='application/json; charset=utf-8',location=None):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(content)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        if location:
            self.send_header('Location',location)
        if self.new_token is not None:
            age=identity.LIFETIME if self.new_token else 0
            self.send_header('Set-Cookie',f'{identity.COOKIE}={self.new_token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={age}')
        self.end_headers()
        self.wfile.write(content)

    def body(self,limit):
        n=int(self.headers.get('Content-Length','0'))
        if n<0 or n>limit:
            raise Problem(413,'请求体过大')
        if not n:
            return {}
        if self.path.startswith('/api/') and self.headers.get_content_type()!='application/json':
            raise Problem(415,'请提交 application/json')
        try:
            data=json.loads(self.rfile.read(n))
        except (ValueError,UnicodeError,RecursionError):
            raise Problem(400,'JSON 格式错误') from None
        if not isinstance(data,dict):
            raise Problem(400,'请提交 JSON 对象')
        return data

    def page(self,path):
        if path=='/login':
            return self.reply(200,Path('login.html').read_bytes(),'text/html; charset=utf-8')
        if path not in PAGES and path not in IMAGES and path not in SAMPLES:
            raise Problem(404,'页面不存在')
        try:
            user,_=identity.authenticate(self.token())
        except Problem:
            return self.reply(303,location='/login?next='+quote(self.path,safe=''))
        if path in ADMIN_PAGES and user['role']!='admin':
            return self.reply(303,location='/showcase')
        if path in IMAGES:
            return self.reply(200,Path(path[1:]).read_bytes(),'image/jpeg')
        if path in SAMPLES:
            file=next(agent(int(path[-1])).rglob(SAMPLES[path]))
            return self.reply(200,file.read_bytes(),'text/csv')
        page=Path(PAGES[path]+'.html').read_text('utf8').replace('</html>','')
        shell=Path('shell.html').read_text('utf8')
        client=Path('client.html').read_text('utf8').replace('__EP_USER__',json.dumps(user))
        html=page.replace('<title>',client+'<title>',1)+shell+'</html>'
        return self.reply(200,html.encode(),'text/html; charset=utf-8')

    def route(self):
        host=f'127.0.0.1:{self.server.server_port}'
        local=self.client_address[0]=='127.0.0.1'
        container=os.environ.get('EP_CONTAINER')=='1'
        public='127.0.0.1:'+os.environ.get('EP_PORT','8767') if container else host
        if self.headers.get('Host')!=public and not (local and self.headers.get('Host')==host):
            raise Problem(403,'工作空间地址无效')
        if not local and not container:
            raise Problem(403,'仅限本机工作空间')
        url=urlsplit(self.path)
        self.query=dict(parse_qsl(url.query))
        method=self.command
        if method=='POST' and self.path.startswith('/hooks/'):
            self.action='Webhook 触发'
            self.user={'username':'Webhook','role':'hook'}
            return operations.receive(self,self.queue())
        if method=='POST' and self.path in ('/demo/product','/demo/images/generations'):
            payload=self.body(100000)
            if self.path=='/demo/product':
                out={'item':{'brief':str(payload['name'])+' | '+str(payload.get('spec','')),'sku':payload.get('sku','')}}
            else:
                out=workflow_http.demo(payload)
            return self.reply(200,json.dumps(out).encode())
        origin=self.headers.get('Origin')
        if origin and origin!='http://'+self.headers.get('Host'):
            raise Problem(403,'请求来源无效')
        if method!='GET' and not origin and ('Cookie' in self.headers or 'Sec-Fetch-Site' in self.headers):
            raise Problem(403,'浏览器请求必须来自本站')
        if url.path.startswith('/api/v1/'):
            status,body=resources.dispatch(self,method,url.path[len('/api/v1'):])
            value=body if url.path=='/api/v1/openapi.json' else {'data':body}
            return self.reply(status,json.dumps(value).encode())
        if method=='GET':
            return self.page(url.path)
        if method=='POST' and self.path=='/':
            self.action='工作台操作'
            user,_=identity.authenticate(self.token())
            self.user=user
            if user['role']!='admin':
                raise Problem(403,'工作台兼容接口仅管理员可用')
            data=self.body(200_000_000)
            op=data.get('op','')
            self.skip_audit=data.get('step') in (21,24,25,26) and op in ('get','list','stage','detail','live','monitor','catalog','timers','hooks','library','file','versions','costs','vault_list','memory_list')
            if op in ('put','backup','upload','submit','retry','cancel','approve','vault_save','vault_remove','timer_add','timer_pause','timer_resume','hook_add','hook_delete','version_add','memory_delete','zip','excel','price'):
                self.action='工作台 · '+op
            elif type(data.get('step'))==int:
                self.action='工作台步骤 '+str(data['step'])[:4]
            self.target=data.get('id','')
            if op=='review' and data.get('step')==24:
                from . import review
                self.queue()
                self.action='商品质检复核'
                value=review.api(data,user['username'])
                return self.reply(200,json.dumps({'data':value}).encode())
            with tempfile.TemporaryDirectory() as tmp:
                value={'data':run(data,Path(tmp))}

            return self.reply(200,json.dumps(value).encode())
        raise Problem(404,'接口不存在')

    def handle_request(self):
        self.trace=uuid.uuid4().hex
        self.started=time.monotonic()
        try:
            self.route()
            return
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            return
        except Problem as exc:
            status,message=exc.status,str(exc)
        except (ValueError,TypeError,KeyError,OverflowError) as exc:
            status,message=422,'请检查请求参数'
            if isinstance(exc,ValueError) and str(exc) in ('商品不存在','任务不存在','找不到对应的单品结果'):
                status,message=404,str(exc)
            if str(exc).startswith('案例资料有变更'):
                status,message=409,str(exc)
        except Exception as exc:
            logging.error('request failed %s %s',self.trace,type(exc).__name__)
            status,message=500,'服务暂时不可用'
        try:
            self.failure(status,message)
        except ConnectionError:
            pass

    do_GET=do_POST=do_DELETE=do_PATCH=do_PUT=handle_request
