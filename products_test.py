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
 p=new('/showcase')
 def click(s):p.click(s)
 def wait(s):p.wait_for_selector(s,timeout=7000)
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




    click('#rail a[href="/products"]')
    for i,(sku,name,price,cost) in enumerate([('BR-01','Carregador portátil',189,76),('BR-02','Bolsa térmica azul',129,48)]):
        click('#create' if not i else '#rows button:has-text("复制")')
        for k,v in dict(sku=sku,name=name,price=price,cost=cost,spec='Cor: Azul').items():p.fill('#'+k,str(v))
        click('#save');wait('#rows tr:has-text("'+sku+'")')
    click('#rows tr:has-text("BR-01") button:has-text("编辑")');p.fill('#price','199');click('#save');wait('td:text("199,00")')
    p.fill('#query','br-01');assert p.locator('#rows tr').count()==1
    click('#rows button:has-text("归档")');wait('#empty');p.select_option('#filter','archived')
    click('#rows button:has-text("恢复")');wait('#empty');p.fill('#query','');p.select_option('#filter','all')
    click('#rows tr:has-text("BR-01") a');wait('#workSku');assert p.input_value('#price')=='199' and p.input_value('#workSku')=='BR-01'
    click('#rail a[href="/products"]');wait('#rows tr:nth-child(2)');click('#selectAll')
    p.screenshot(path=work/'products.png')
    click('#run');wait('#enqueue');p.screenshot(path=work/'products-flow.png')
    job=submit('商品中心 · 巴西站素材');until(job,['完成','需复核','失败','部分失败'])
    print(state(job),[x['err'] for x in query(job) if x['err']]);assert state(job) in ['完成','需复核'] and len(query(job))==14
    click('#submittedLink');wait('#stages tr')
    with p.expect_download() as dl:click('#actions button:has-text("ZIP")')
    dst=work/'products-demo.zip';dl.value.save_as(dst)
    with zipfile.ZipFile(dst) as z:
        print(z.namelist());assert z.testzip() is None and len(z.namelist())==5
        assert b'199' in z.read('summary.csv')
    p.screenshot(path=work/'products-history.png',full_page=True)
    click('#rail a[href="/monitor"]');wait('#runs a')
    click('#rail a[href="/products"]');wait('#rows tr:nth-child(2)');p.select_option('#filter','batch');wait('#rows tr:has-text("2 件商品")')
    click('#rail a[href*="timers"]');wait('#timersPage');click('#rail a[href*="costs"]');wait('#costSummary')
    click('#rail a[href*="models"]');wait('#modelCenter')
    click('#rail a[href="/products"]');wait('#rows tr')
    p.set_viewport_size({'width':390,'height':840});click('#burger');click('#rail a[href="/showcase"]');wait('#batch')
    assert not errors;print('PASS')
 finally:
    print(errors,p.inner_text('body')[-400:]);p.screenshot(path=work/'prod-end.png');b.close();server.shutdown()

