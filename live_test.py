from app import *
import browser_fixture
import storage,jobs,threading,time,sqlite3
from patchright.sync_api import sync_playwright
from contextlib import closing
work=R/'.test-work'
work.mkdir(exist_ok=True)
# Wait for the worker process (including its scheduler threads) to exit before cleanup on Windows.
if len(sys.argv)==1:
    with tempfile.TemporaryDirectory(dir=work) as folder:
        subprocess.run([sys.executable,'-u',__file__,folder],check=True)
    sys.exit()
storage.ROOT=Path(sys.argv[1])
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
    time.sleep(1.1)
    packet=json.loads(request['messages'][-1]['content'])
    sku=packet['product']['sku']
    if not packet['results']:result={'tool':'writer' if sku=='BAG-02' else 'price'}
    elif len(packet['results'])==1 and sku=='PAT-01':result={'tool':'writer'}
    else:result={'final':sku+' · '+('回访' if packet['memory'] else '初次')+' · '+packet['results'][-1]['name']}
    obj=dict(choices=[dict(message=dict(content=json.dumps(result)))],usage=dict(prompt_tokens=100,completion_tokens=50))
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
    click('#closeVault')
    click('aside button:has-text("模型设置")');click('#addModel')
    p.fill('#providerName','本机文本');p.fill('#providerModel','tests');p.fill('#providerUrl',site+'/v1')
    p.wait_for_selector('#providerVault option:nth-child(2)',state='attached')
    p.select_option('#providerVault',index=1);p.check('#asDefault');click('#saveModel');wait('#profileRows button')
    p.reload();wait('#name');click('#launchGraph')

    click('#manageTemplates');click('#agentPreset');click('[data-node=products]');click('#loadExample');wait('.itemDetail:nth-child(3)');click('#closePanel')
    click('#fit');p.screenshot(path=work/'canvas-v2.png')
    click('[data-node=planner]');p.select_option('[data-opt=mode]','api');p.select_option('[data-opt=dest]','copy');click('#commit');print(p.inner_text('#inlineError'));click('#closePanel')

    job=submit('巴西站 · 运营助手')
    click('#watch');wait('.tile.busy');wait('.wire.busy');wait('#events .event.busy')
    print('RUNNING',p.inner_text('#status'),p.inner_text('#events'))
    p.screenshot(path=work/'running.png',full_page=True)
    wait('#play:enabled')
    print('END',p.inner_text('#count'),p.inner_text('#events'))
    assert '21 / 21' in p.inner_text('#count') and len(calls)==7
    assert p.locator('#events .event').count()==5
    assert p.locator('.wire.busy').count()==0
    p.screenshot(path=work/'agent-timeline.png',full_page=True)
    left=p.locator('[data-node=remember]').bounding_box()
    right=p.locator('[data-node=pack]').bounding_box()
    p.mouse.click((left['x']+left['width']+right['x'])/2,left['y']+left['height']/2)
    wait('#inspect')
    assert json.loads(p.inner_text('#ins'))['memory']==json.loads(p.inner_text('#outs'))['agentResult'] and 'PAT-01' in p.inner_text('#ins')
    p.keyboard.press('Escape')
    click('[data-node=planner]');wait('#inspect');assert 'agentTrace' in p.inner_text('#outs');p.keyboard.press('Escape')
    click('#play');wait('.tile.busy');click('#play');click('#end')
    p.select_option('#sku',index=1);p.wait_for_function("document.querySelectorAll('#events .event').length===3")
    click('#back');wait('#stages tr');wait('#openLive')
    with p.expect_download() as dl:click('#actions button:has-text("ZIP")')
    dst=work/'live-results.zip';dl.value.save_as(dst)
    with zipfile.ZipFile(dst) as z:assert z.testzip() is None and len(z.namelist())==7
    click('#openLive');wait('#play:enabled');assert p.locator('#events .event').count()==5
    assert not errors;print('PASS')
 finally:
    print('ERRORS',errors)
    if not p.is_closed():print(p.inner_text('body')[-450:]);p.screenshot(path=work/'live-end.png')
    b.close();server.shutdown();mock.shutdown()

