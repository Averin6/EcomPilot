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
midway='--midway' in sys.argv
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
    if not midway:el=p.locator('.itemDetail').nth(1);el.locator('summary').first.click();el.locator('[data-column=price]').fill('oops');el.locator('.editRow').click();wait('#batchAll:enabled')
    click('#enqueue');print(p.inner_text('#outbound'));p.select_option('#frequency','once')
    p.fill('#due',datetime.datetime.fromtimestamp(time.time()+5).strftime('%Y-%m-%dT%H:%M:%S'))
    click('#submitJob');wait('#submittedLink');p.close()
    for _ in range(55):
        first=jobs.PYQUEUE.api({'op':'timers'})[0]['lastjob']
        if first:break
        time.sleep(.2)
    assert first
    until(first,['部分失败','失败','需复核','完成'])
    p=new('/history?view=timers');wait('#scheduleList a');p.screenshot(path=out/'timers.png');click('#scheduleList a');wait('#stages tr')
    print(p.inner_text('#info'),len(calls))
    click('#actions button:has-text("从断点续跑")');p.fill('#fix0','{}' if midway else '{"price":129}');click('#acceptAction')
    p.wait_for_function("location.hash!=='#"+first+"'")
    second=p.url.split('#')[1];until(second,['需复核','完成','失败','部分失败'])
    p.reload();wait('#stages tr');print(p.inner_text('#info'),len(calls));p.screenshot(path=out/'resume.png')
    assert state(second) in ('需复核','完成') and sum(x['reused'] for x in query(second))==(18 if midway else 14)
    with p.expect_download() as dl:click('#actions button:has-text("ZIP")')
    dl.value.save_as(out/'resume-test.zip')
    with zipfile.ZipFile(out/'resume-test.zip') as z:assert z.testzip() is None;print(len(z.namelist()))
    p.goto(url+'/history?view=costs');wait('#costRows tr');print(p.inner_text('#costSummary'));p.screenshot(path=out/'ai-costs.png')
    with p.expect_download() as dl:click('#costExport')
    dl.value.save_as(out/'cost-test.csv')
    assert len(calls)==(10 if midway else 9) and '0.036' in p.inner_text('#costSummary') and not errors
 finally:
    print('ERRORS',errors)
    if not p.is_closed():print(p.inner_text('body')[-550:]);p.screenshot(path=work/'auto-end.png')
    b.close();server.shutdown();mock.shutdown()
