from app import *
import browser_fixture
import storage,jobs,threading,time,sqlite3
from patchright.sync_api import sync_playwright
from contextlib import closing
work=R/'.test-work'
work.mkdir(exist_ok=True)
tmp=tempfile.TemporaryDirectory(dir=work)
storage.ROOT=Path(tmp.name)
class TestHandler(Handler):
    def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',0),TestHandler)
threading.Thread(target=server.serve_forever,daemon=True).start()
url='http://127.0.0.1:'+str(server.server_port)
midway=True
out=work if midway else R.parent
calls=[]
failed=threading.Event()
class Mock(BaseHTTPRequestHandler):
 def do_POST(self):
    request=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
    calls.append(request)
    prompt=request['messages'][-1]['content']
    if midway and 'Bolsa térmica' in prompt and '15秒配音稿' in prompt and not failed.is_set():
        failed.set();self.send_error(503);return
    if midway and 'Patinete' in prompt and '15秒配音稿' in prompt:self.send_error(503);return
    self.send_response(200);self.end_headers()
    self.wfile.write(json.dumps(dict(choices=[dict(message=dict(content='Produto para teste. Confira os detalhes.'))],usage=dict(prompt_tokens=1000,completion_tokens=500))).encode())
mock=ThreadingHTTPServer(('127.0.0.1',0),Mock)
threading.Thread(target=mock.serve_forever,daemon=True).start()
import datetime
with sync_playwright() as pw:
 b=pw.chromium.launch(channel='msedge',headless=True)
 errors=[]
 def new(path=''):
    p=b.new_page(viewport={'width':1560,'height':980});browser_fixture.sign_in(p,server);p.set_default_timeout(10000)
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.on('dialog',lambda e:e.accept());p.goto(url+path);return p
 p=new()
 def click(s):p.click(s)
 def wait(s):p.wait_for_selector(s,timeout=20000)
 def submit(name,count=4):
    click('#enqueue');p.fill('#taskTitle',name);p.select_option('#parallelism',str(count));click('#submitJob')
    wait('#submittedLink')
    return p.locator('#submittedLink').get_attribute('href').split('#')[1]
 def query(job):return jobs.PYQUEUE.api({'op':'detail','id':job})
 def state(job):return next(x for x in jobs.PYQUEUE.api({'op':'list'}) if x['id']==job)['status']
 def until(job,wanted):
    for i in range(180):
        if state(job) in wanted:return
        time.sleep(.2)
    raise AssertionError((state(job),query(job)))
 try:

    p.goto(url+'/history?view=costs')
    for k,v in [('rateModel','tests'),('pin','2'),('pout','4'),('pimg','0.05')]:p.fill('#'+k,v)
    click('#saveRate');wait('#rates button')
    p.goto(url);wait('#name');click('aside button:has-text("模型设置")')
    p.fill('#url','http://127.0.0.1:'+str(mock.server_port)+'/v1');p.fill('#lm','tests');p.check('#ai')
    click('#launchGraph');click('#manageTemplates');click('#batchPreset');click('[data-node=b15]')
    click('#loadExample');wait('.itemDetail:nth-child(3)')

    click('#versionOpen');p.fill('#versionName','巴西站 · 基线');click('#versionSave');wait('#versionList button');click('#versionsBox button:has-text("关闭")')
    def add():
        if not p.locator('[data-type="13"]').is_visible():click('#libBtn')
        click('[data-type="13"]');click('#fit')
    add()
    click('#versionOpen');click('#versionList button:has-text("对比")')
    wait('#versionDiff:text("新增")');print(p.inner_text('#versionDiff'));p.screenshot(path=work/'version-compare.png')
    click('#versionList button:has-text("回滚")');p.wait_for_selector('#versionsBox',state='hidden')
    assert p.locator('#blocks .block').count()==7
    add()
    a=p.locator('[data-node=b5] [data-port=error]');target=p.locator('#blocks .block').last
    a.drag_to(target);p.wait_for_timeout(300)
    print('edges',p.inner_text('#graphCount'),p.inner_text('#feedback'))
    assert p.locator('#wires .hit').count()==8
    click('#enqueue');p.select_option('#frequency','hook')
    click('#queueForm summary');p.fill('#retryCount','1');p.fill('#retryDelay','1');p.fill('#networkTimeout','15')
    click('#submitJob');wait('#hookUrl')
    endpoint=p.input_value('#hookUrl');token=p.input_value('#hookToken')
    assert p.request.post(endpoint,data={'event':'fake'}).status==401
    click('#fireHook');wait('#hookResponse a');job=p.locator('#hookResponse a').get_attribute('href').split('#')[1]
    click('#fireHook');wait('#hookResponse a:text("事件重复")')
    click('#hookResponse a');wait('#stages tr')
    until(job,['完成','需复核','部分失败','失败'])
    p.reload();wait('#stages tr');print(p.inner_text('#info'),len(calls))
    print([(x['sku'],x['node'],x['status'],x['retries']) for x in query(job) if x['node']=='b5' or len(x['node'])>4])
    assert len(calls)==11 and state(job)=='需复核' and len(jobs.PYQUEUE.api(dict(op='list')))==1
    assert len([x for x in query(job) if len(x['node'])>4 and x['status']=='完成'])==1
    with p.expect_download() as dl:click('#actions button:has-text("ZIP")')
    dl.value.save_as(work/'ops-result.zip')
    with zipfile.ZipFile(work/'ops-result.zip') as z:assert z.testzip() is None
    midway=False
    fresh=p.request.post(endpoint,headers={'Authorization':'Bearer '+token},data={'event':'normal-02'})
    assert fresh.status==202
    second=fresh.json()['job']
    until(second,['完成','需复核','失败','部分失败'])
    p.goto(url+'/history#'+second);wait('#stages tr')
    assert len(calls)==20 and len([x for x in query(second) if x['node']=='b9' and x['status']=='完成'])==3
    for label,ext in [('ZIP','zip'),('Excel','xlsx')]:
        with p.expect_download() as dl:click('#actions button:has-text("'+label+'")')
        dst=work/('webhook-result.'+ext)
        dl.value.save_as(dst)
        with zipfile.ZipFile(dst) as z:assert z.testzip() is None
    p.goto(url+'/monitor');wait('#hooks button');wait('#errors tbody tr');print(p.inner_text('#metrics'));p.screenshot(path=work/'monitor.png',full_page=True)
    assert p.locator('#errors tbody tr').count()==3
    click('#hooks button');p.wait_for_selector('#hooks button',state='detached')
    assert p.request.post(endpoint,headers={'Authorization':'Bearer '+token},data={'event':'late'}).status==401
    assert not errors
    print('PASS')
 finally:
    print('ERRORS',errors)
    if not p.is_closed():print(p.inner_text('body')[-450:]);p.screenshot(path=work/'ops-end.png')
    b.close();server.shutdown();mock.shutdown()
