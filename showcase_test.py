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



    for k,status in [('batch','需复核'),('agent','完成'),('repair','部分失败')]:
        p.goto(url+'/showcase');wait('#metrics article');click('#'+k);wait('#enqueue')
        job=submit(k);until(job,['需复核','部分失败','失败','完成']);print(k,state(job));assert state(job)==status
    click('#submittedLink');click('#actions button:has-text("从断点续跑")')
    p.fill('#fix0','{"price":129}');click('#acceptAction');p.wait_for_function("location.hash!=='#"+job+"'")
    second=p.url.split('#')[1];until(second,['需复核','完成'])
    assert sum(x['reused'] for x in query(second))==14
    p.goto(url+'/showcase');wait('.record');p.screenshot(path=work/'showcase.png',full_page=True)
    assert not errors;print('PASS')
 finally:
    print(errors,p.inner_text('body')[-250:]);b.close();server.shutdown()
