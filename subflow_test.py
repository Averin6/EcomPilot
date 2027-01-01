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
    if self.headers.get('Authorization')!='Bearer '+testkey:self.send_error(401);return
    self.send_response(200);self.end_headers()
    if self.path=='/product':
        obj={'item':{'brief':request['name'],'tags':['brazil']}}
    else:
        obj=dict(choices=[dict(message=dict(content='Texto '+request['messages'][-1]['content']))],usage=dict(prompt_tokens=100,completion_tokens=50))
    self.wfile.write(json.dumps(obj).encode())
import secrets
testkey=secrets.token_hex(24)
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
    click('#enqueue');p.wait_for_timeout(350);print('queue',p.inner_text('#feedback'));p.fill('#taskTitle',name);p.select_option('#parallelism',str(count));click('#submitJob')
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


    site='http://127.0.0.1:'+str(mock.server_port)
    wait('#name');click('#vaultOpen')
    p.fill('#vaultName','本机联调');p.fill('#vaultSite',site);p.fill('#vaultSecret',testkey);click('#vaultSave');wait('#vaultRows button')
    p.screenshot(path=work/'credentials.png');click('#closeVault')
    click('aside button:has-text("模型设置")');click('#addModel')
    p.fill('#providerName','本机文本');p.fill('#providerModel','tests');p.fill('#providerUrl',site+'/v1')
    p.wait_for_selector('#providerVault option:nth-child(2)',state='attached')
    p.select_option('#providerVault',index=1);p.check('#asDefault');click('#saveModel');wait('#profileRows button')
    p.reload();wait('#name');click('#launchGraph')
    def empty():
        if not p.locator('#emptyGraph').is_visible():click('#libBtn')
        click('#emptyGraph')
    def add(k):
        sel='[data-type="'+str(k)+'"]'
        if not p.locator(sel).is_visible():click('#libBtn')
        click(sel);click('#fit')
        return p.locator('#blocks .block').last.get_attribute('data-node')
    def block(i):return p.locator('[data-node="'+i+'"]')
    def link(a,b):
        click('#fit');block(a).locator('.port.out').first.drag_to(block(b));print(p.inner_text('#feedback'))
    def save():
        click('#commit');print('commit',p.inner_text('#feedback'),p.inner_text('#inlineError'));assert not p.inner_text('#inlineError'),p.inner_text('#inlineError');click('#closePanel')
    empty();a=add(16);ai=add(14);link(a,ai)
    block(a).click();p.fill('[data-opt=endpoint]',site+'/product')
    p.wait_for_selector('#httpVault option:nth-child(2)',state='attached');p.select_option('#httpVault',index=1);save()
    block(ai).click();p.select_option('[data-opt=mode]','api');p.select_option('[data-opt=dest]','copy');save()
    block(ai).click();click('#mapping summary:has-text("表达式")')
    p.select_option('#exprSource',a+'.httpValue');click('#insertExpr')
    assert a in p.input_value('#exprText')
    p.fill('#exprText','{{input.name | upper}} · {{input.price | mul:2}}')
    assert '4398' in p.inner_text('#exprPreview')
    p.screenshot(path=work/'expression.png')
    p.fill('#exprText','{{'+a+'.httpBody.item.tags.0 | upper}} · {{'+a+'.httpValue}} · {{input.sku}} · {{input.price | mul:2}}')
    click('#exprSave');click('#closePanel')
    click('#versionOpen');p.fill('#versionName','读取商品并生成文案');click('#versionSave');wait('#versionList button');click('#versionsBox button:has-text("关闭")')
    empty();entry=add(15);child=add(20);end=add(9);link(entry,child);link(child,end)
    block(child).click();p.wait_for_selector('#childVersion option:nth-child(2)',state='attached')
    p.select_option('#childVersion',index=1);save()
    click('#arrange');click('#fit');block(entry).click();click('#loadExample');wait('.itemDetail:nth-child(3)');click('#closePanel')
    p.reload();wait('#name');click('#launchGraph');wait('[data-node="'+child+'"]')
    p.screenshot(path=work/'child-flow.png')
    job=submit('子工作流 · 三件商品');until(job,['完成','需复核','部分失败','失败'])
    click('#submittedLink');wait('#stages tr');print(p.inner_text('#info'))
    print('calls',len(calls),[(x['node'],x['err']) for x in query(job) if x['err']])
    assert state(job)=='完成' and len(calls)==6
    assert any('BRAZIL' in str(x) and 'PAT-01' in str(x) and '4398' in str(x) for x in calls)
    p.screenshot(path=work/'child-history.png',full_page=True)
    with p.expect_download() as dl:click('#actions button:has-text("ZIP")')
    dst=work/'child-result.zip';dl.value.save_as(dst)
    with zipfile.ZipFile(dst) as z:
        assert z.testzip() is None and len(z.namelist())==7
        assert all(b'BRAZIL' in z.read(n) for n in z.namelist() if n.endswith('json'))
    assert all(testkey.encode() not in f.read_bytes() for f in storage.ROOT.glob('*.sqlite3*'))
    keyid=jobs.PYQUEUE.api({'op':'vault_list'})[0]['id']
    def check_denied(target):
        try:run(dict(step=17,token=dict(vault=keyid),url=target,method='POST'),work)
        except ValueError as e:assert '凭证' in str(e)
        else:raise AssertionError('credential not blocked')
    check_denied(url+'/product')
    p.goto(url);wait('#name');click('#vaultOpen');click('#vaultRows button:has-text("更新")')
    testkey=secrets.token_hex(24)
    p.fill('#vaultSecret',testkey);p.fill('#vaultName','更新测试');click('#vaultSave');wait('#vaultRows b:text("更新测试")')
    assert run(dict(step=17,token=dict(vault=keyid),url=site+'/product',method='POST',body={'name':'v2'}),work)['status']==200
    click('#vaultRows button:has-text("删除")');p.wait_for_selector('#vaultRows button',state='detached')
    check_denied(site+'/product')
    assert not errors
    print('PASS')
 finally:
    print('ERRORS',errors)
    if not p.is_closed():print(p.inner_text('body')[-430:]);p.screenshot(path=work/'sub-end.png')
    b.close();server.shutdown();mock.shutdown()
